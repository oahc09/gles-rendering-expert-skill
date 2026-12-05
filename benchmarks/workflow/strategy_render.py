"""Fixed GLES render controls for resolve scheduling and dynamic buffer retirement."""

import ctypes as c
from time import perf_counter_ns


class Unsupported(RuntimeError):
    pass


class RingFailure(RuntimeError):
    def __init__(self, kind, reason, *, frame=None, slot=None, gl_error=None, result=None,
                 wait_results=(), wait_ns=0):
        super().__init__(reason)
        self.details = {'kind': kind, 'reason': reason, 'frame': frame, 'slot': slot,
                        'gl_error': gl_error, 'result': result, 'wait_results': list(wait_results),
                        'wait_ns': wait_ns, 'cleanup_errors': []}


class GLError(RuntimeError):
    def __init__(self, operation, code):
        super().__init__(f'{operation}: GLES error {code:#x}')
        self.code = code


class Target:
    def __init__(self, host):
        self.host = host
        self.objects = []

    def __enter__(self):
        return self

    def teardown(self):
        operations = [('glBindFramebuffer', [c.c_uint] * 2, 0x8D40, 0),
                      ('glBindVertexArray', [c.c_uint], 0),
                      ('glUseProgram', [c.c_uint], 0)]
        operations.extend(('glDelete' + kind, [c.c_int, c.c_void_p], 1, c.byref(name))
                          for kind, name in reversed(self.objects))
        return operations

    def __exit__(self, *exc):
        for name, signature, *args in self.teardown():
            self.call(name, signature, *args)

    def cleanup(self, operations):
        errors = []
        for name, signature, *args in operations:
            try:
                self.call(name, signature, *args)
                if code := self.host.error():
                    raise GLError(name, code)
            except (RuntimeError, ValueError, OSError) as error:
                errors.append({'operation': name, 'reason': str(error), 'gl_error': getattr(error, 'code', None)})
        return errors

    def call(self, name, signature, *args, returns=None):
        return self.host.fn(name, returns, signature)(*args)

    def make(self, kind):
        name = c.c_uint()
        self.call('glGen' + kind, [c.c_int, c.c_void_p], 1, c.byref(name))
        self.objects.append((kind, name))
        return name

    def framebuffer(self, samples):
        u, i = c.c_uint, c.c_int
        fb, color = self.make('Framebuffers'), self.make('Renderbuffers')
        self.call('glBindFramebuffer', [u, u], 0x8D40, fb)
        self.call('glBindRenderbuffer', [u, u], 0x8D41, color)
        if samples:
            self.call('glRenderbufferStorageMultisample', [u, i, u, i, i], 0x8D41, samples, 0x8058, 4, 4)
        else:
            self.call('glRenderbufferStorage', [u, u, i, i], 0x8D41, 0x8058, 4, 4)
        self.call('glFramebufferRenderbuffer', [u] * 4, 0x8D40, 0x8CE0, 0x8D41, color)
        if self.call('glCheckFramebufferStatus', [u], 0x8D40, returns=u) != 0x8CD5:
            raise RuntimeError('RGBA8 framebuffer incomplete')
        return fb

    def read(self, fb):
        u, i, p = c.c_uint, c.c_int, c.c_void_p
        self.call('glBindFramebuffer', [u, u], 0x8D40, fb)
        pixels = (c.c_ubyte * 64)()
        self.call('glReadPixels', [i] * 4 + [u, u, p], 0, 0, 4, 4, 0x1908, 0x1401, pixels)
        error = self.host.error()
        if error:
            raise GLError('glReadPixels', error)
        return list(pixels)


def resolve_scope(samples, *, intermediate_consumer=False, same_format=True, generation_matches=True):
    return samples >= 2 and not intermediate_consumer and same_format and generation_matches


def resolve_once(host, variant, *, use_depth=False, discard_depth=False):
    u, i, f = c.c_uint, c.c_int, c.c_float
    with Target(host) as gl:
        max_samples = i()
        gl.call('glGetIntegerv', [u, c.c_void_p], 0x8D57, c.byref(max_samples))
        samples = min(4, max_samples.value)
        if not resolve_scope(samples):
            raise Unsupported('multisample RGBA8 unavailable')
        source = gl.framebuffer(samples)
        if use_depth:
            depth = gl.make('Renderbuffers')
            gl.call('glBindRenderbuffer', [u, u], 0x8D41, depth)
            gl.call('glRenderbufferStorageMultisample', [u, i, u, i, i], 0x8D41, samples, 0x81A5, 4, 4)
            gl.call('glFramebufferRenderbuffer', [u] * 4, 0x8D40, 0x8D00, 0x8D41, depth)
            if gl.call('glCheckFramebufferStatus', [u], 0x8D40, returns=u) != 0x8CD5:
                raise Unsupported('multisample depth/color framebuffer incomplete')
        output = gl.framebuffer(0)

        def clear(red, green, blue):
            gl.call('glBindFramebuffer', [u, u], 0x8D40, source)
            gl.call('glClearColor', [f] * 4, red, green, blue, 1)
            gl.call('glClear', [u], 0x4100 if use_depth else 0x4000)

        def resolve():
            gl.call('glBindFramebuffer', [u, u], 0x8CA8, source)
            gl.call('glBindFramebuffer', [u, u], 0x8CA9, output)
            gl.call('glBlitFramebuffer', [i] * 8 + [u, u], 0, 0, 4, 4, 0, 0, 4, 4, 0x4000, 0x2600)

        gl.call('glDisable', [u], 0x0BD0)
        clear(1, 0, 0)
        if variant != 'candidate':
            resolve()
        clear(0, 1, 0)
        if variant != 'negative':
            resolve()
        if discard_depth:
            gl.call('glBindFramebuffer', [u, u], 0x8D40, source)
            gl.call('glInvalidateFramebuffer', [u, i, c.c_void_p], 0x8D40, 1, (u * 1)(0x8D00))
        return {'pixels': gl.read(output), 'samples_requested': samples,
                'resolve_count': 2 if variant == 'baseline' else 1, 'depth_invalidated': discard_depth}


SYNC_COMPLETE = {0x911A, 0x911C}


class FenceWaitError(RingFailure):
    def __init__(self, result, frame, slot, wait_results, wait_ns):
        super().__init__('FENCE_TIMEOUT' if result == 0x911B else 'FENCE_WAIT_FAILED',
                         f'fence slot stopped before overwrite: {result:#x}', result=result,
                         frame=frame, slot=slot, wait_results=wait_results, wait_ns=wait_ns)


def may_reuse(sync_result, slot_generation, context_generation):
    return slot_generation == context_generation and (sync_result is None or sync_result in SYNC_COMPLETE)


FENCE_VERTEX = """#version 300 es
layout(location=0) in vec4 inputColor;
flat out vec4 vertexColor;
void main(){
    vec2 position=vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position=vec4(position*2.0-1.0,0.0,1.0);
    vertexColor=inputColor;
}"""
FENCE_FRAGMENT = """#version 300 es
precision highp float;
flat in vec4 vertexColor;
out vec4 color;
void main(){color=vertexColor;}"""
COLORS = ((1., 0., 0., 1.), (0., 1., 0., 1.), (0., 0., 1., 1.), (1., 1., 1., 1.))


def render_ring(host, variant):
    u, i, p, f = c.c_uint, c.c_int, c.c_void_p, c.c_float
    use_ring = variant == 'candidate'
    fences = {}
    gl = Target(host)
    cleanup_errors = []
    program = frame = slot = None
    wait_ns = submit_ns = 0
    waits = []
    failure = None
    try:
        program, status = host.program({'shader.vert': FENCE_VERTEX, 'shader.frag': FENCE_FRAGMENT})
        if not status['compile'] or not status['link']:
            raise RuntimeError('ring shader failed: ' + str(status))
        fb = gl.framebuffer(0)
        vao = gl.make('VertexArrays')
        slots = [gl.make('Buffers') for _ in range(2 if use_ring else 1)]
        gl.call('glUseProgram', [u], program)
        gl.call('glBindVertexArray', [u], vao)
        gl.call('glDisable', [u], 0x0BD0)
        gl.call('glViewport', [i] * 4, 0, 0, 4, 4)
        gl.call('glEnable', [u], 0x0C11)
        gl.call('glEnableVertexAttribArray', [u], 0)
        for frame in range(8):
            slot = frame % len(slots)
            if slot in fences:
                t0 = perf_counter_ns()
                wait = gl.call('glClientWaitSync', [p, u, c.c_uint64], fences[slot], 1, 5_000_000, returns=u)
                wait_ns += perf_counter_ns() - t0
                waits.append(wait)
                if not may_reuse(wait, 1, 1):
                    failure = FenceWaitError(wait, frame, slot, waits, wait_ns)
                    failure.details['gl_error'] = host.error()
                    raise failure
                sync = fences.pop(slot)
                retired = gl.cleanup([('glDeleteSync', [p], sync)])
                if retired:
                    cleanup_errors.extend(retired)
                    raise RingFailure('RING_CLEANUP_FAILED', 'slot fence could not be retired',
                                      frame=frame, slot=slot, gl_error=retired[0]['gl_error'],
                                      wait_results=waits, wait_ns=wait_ns)
            color = COLORS[frame % 4] if variant != 'negative' else COLORS[0]
            raw = (f * 12)(*(color * 3))
            t0 = perf_counter_ns()
            gl.call('glBindBuffer', [u, u], 0x8892, slots[slot])
            if not use_ring or frame < len(slots):
                gl.call('glBufferData', [u, c.c_ssize_t, p, u], 0x8892, 48, raw, 0x88E0)
            else:
                gl.call('glBufferSubData', [u, c.c_ssize_t, c.c_ssize_t, p], 0x8892, 0, 48, raw)
            gl.call('glVertexAttribPointer', [u, i, u, c.c_ubyte, i, p], 0, 4, 0x1406, 0, 0, None)
            gl.call('glScissor', [i] * 4, frame % 4, (frame // 4) * 2, 1, 2)
            gl.call('glDrawArrays', [u, i, i], 4, 0, 3)
            if error := host.error():
                raise GLError('ring draw', error)
            if use_ring:
                fence = gl.call('glFenceSync', [u, u], 0x9117, 0, returns=p)
                if not fence:
                    raise RingFailure('FENCE_CREATE_FAILED', 'glFenceSync returned null', frame=frame,
                                      slot=slot, gl_error=host.error(), wait_results=waits, wait_ns=wait_ns)
                fences[slot] = fence
            else:
                gl.call('glFinish', [])
            submit_ns += perf_counter_ns() - t0
        observation = {'pixels': gl.read(fb), 'wait_ns': wait_ns, 'wait_results': waits,
                       'cpu_submit_and_baseline_sync_ns': submit_ns, 'logical_buffer_bytes': len(slots) * 48}
    except RingFailure as error:
        failure = error
    except (RuntimeError, ValueError, OSError) as error:
        failure = RingFailure('RING_RENDER_FAILED', str(error), frame=frame, slot=slot,
                              gl_error=getattr(error, 'code', None), wait_results=waits, wait_ns=wait_ns)
    finally:
        operations = [('glDisable', [u], 0x0C11)]
        operations.extend(('glDeleteSync', [p], fence) for fence in fences.values())
        if program:
            operations.append(('glDeleteProgram', [u], program))
        cleanup_errors.extend(gl.cleanup(operations))
        cleanup_errors.extend(gl.cleanup(gl.teardown()))
    if cleanup_errors:
        if failure is None:
            failure = RingFailure('RING_CLEANUP_FAILED', 'ring cleanup failed', frame=frame, slot=slot,
                                  gl_error=cleanup_errors[0]['gl_error'], wait_results=waits, wait_ns=wait_ns)
        failure.details['cleanup_errors'].extend(cleanup_errors)
    if failure is not None:
        raise failure
    return observation
