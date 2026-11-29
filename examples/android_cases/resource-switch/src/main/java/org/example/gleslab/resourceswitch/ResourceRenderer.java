package org.example.gleslab.resourceswitch;

import android.opengl.GLSurfaceView;
import android.os.SystemClock;

import java.nio.ByteBuffer;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.List;
import java.util.function.Consumer;

import javax.microedition.khronos.egl.EGLConfig;
import javax.microedition.khronos.opengles.GL10;

import static android.opengl.GLES30.*;
import static org.example.gleslab.resourceswitch.ResourceSwitchActivity.trace;

/** GL objects and request publication are owned by the GLSurfaceView render thread. */
final class ResourceRenderer implements GLSurfaceView.Renderer {
    private static final int MAX_RETIRED = 4;
    private static final String VERTEX = "#version 300 es\n"
            + "void main(){vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);"
            + "gl_Position=vec4(p*2.0-1.0,0.0,1.0);}";
    private static final String FRAGMENT = "#version 300 es\nprecision highp float;"
            + "uniform sampler2D asset;out vec4 color;"
            + "void main(){color=texture(asset,vec2(0.5));}";

    private final ResourceSwitchActivity app;
    private final List<Retired> retired = new ArrayList<>();
    private final ByteBuffer oracle = ByteBuffer.allocateDirect(4);
    private long latest;
    private long context;
    private long drawable;
    private long contextSession;
    private int width;
    private int height;
    private int texture;
    private int program;
    private int quarantined;
    private String driverKey;
    private String programKey;
    private ResourceAsset resident;
    private ResourceSwitchActivity.Request residentRequest;
    private ResourceSwitchActivity.Request pendingReadback;

    private record Retired(int texture, long fence, ResourceSwitchActivity.Request owner) {}

    ResourceRenderer(ResourceSwitchActivity app) { this.app = app; }

    @Override public void onSurfaceCreated(GL10 ignored, EGLConfig config) {
        contextSession = app.session();
        context++;
        width = height = texture = program = quarantined = 0;
        resident = null;
        residentRequest = pendingReadback = null;
        retired.clear(); // The previous EGL context owned those names.
        programKey = null;
        driverKey = glGetString(GL_VENDOR) + "|" + glGetString(GL_RENDERER) + "|" + glGetString(GL_VERSION)
                + "|" + VERTEX.hashCode() + "|" + FRAGMENT.hashCode();
        glDisable(GL_DITHER);
        trace("context_created", null, "context=" + context + " session=" + contextSession
                + " renderer=" + glGetString(GL_RENDERER) + " version=" + glGetString(GL_VERSION));
    }

    @Override public void onSurfaceChanged(GL10 ignored, int w, int h) {
        boolean first = width == 0;
        width = w;
        height = h;
        drawable++;
        pendingReadback = null;
        glViewport(0, 0, w, h);
        trace("drawable_changed", null, "context=" + context + " drawable=" + drawable + " size=" + w + "x" + h);
        if (first && w > 0 && h > 0) app.startCold(contextSession);
    }

    void request(long session, String scene, String file, boolean stale,
                 java.util.concurrent.CountDownLatch hold,
                 Consumer<ResourceSwitchActivity.Request> accept) {
        if (session != contextSession || !app.isActive(session) || width <= 0) {
            if (hold != null) hold.countDown();
            trace("request_without_drawable", null, "scene=" + scene);
            return;
        }
        ResourceSwitchActivity.Request request = new ResourceSwitchActivity.Request(
                session, context, drawable, ++latest, scene, file, stale, hold);
        trace("request", request, "asset=" + file);
        accept.accept(request);
    }

    void cancel(String reason) {
        latest++;
        trace("cancel", null, "new_req=" + latest + " reason=" + reason);
    }

    private boolean current(ResourceSwitchActivity.Request request) {
        return app.isActive(request.session()) && contextSession == request.session()
                && context == request.context() && drawable == request.drawable() && latest == request.sequence();
    }

    void completed(ResourceSwitchActivity.Request request, ResourceAsset asset, String problem) {
        if (!current(request)) {
            trace("discard_stale", request, "current_req=" + latest + " current_context=" + context
                    + " current_drawable=" + drawable);
            return;
        }
        if (problem != null) {
            reject(request, problem);
            return;
        }
        boolean reuse = resident == asset && texture != 0;
        if (!reuse && texture != 0 && retired.size() + quarantined >= MAX_RETIRED) {
            reject(request, "GPU retirement budget");
            return;
        }
        int nextTexture = reuse ? texture : upload(request, asset);
        if (nextTexture == 0) {
            reject(request, "texture upload failed");
            return;
        }
        int nextProgram = programFor(request);
        if (nextProgram == 0 || !current(request)) {
            discardNew(reuse, nextTexture, nextProgram);
            if (nextProgram == 0 && current(request)) reject(request, "shader link failed");
            else trace("discard_stale_after_upload", request, "");
            return;
        }
        if (!reuse && texture != 0) {
            long fence = glFenceSync(GL_SYNC_GPU_COMMANDS_COMPLETE, 0);
            if (fence == 0) {
                discardNew(false, nextTexture, nextProgram);
                reject(request, "retirement fence creation failed");
                return;
            }
            glFlush();
            retired.add(new Retired(texture, fence, residentRequest));
            trace("retire_queued", residentRequest, "texture=" + texture + " fence=" + fence);
        }
        if (reuse) trace("shared_texture_reused", request, "texture=" + texture);
        if (program != 0 && program != nextProgram) glDeleteProgram(program);
        program = nextProgram;
        programKey = driverKey;
        texture = nextTexture;
        resident = asset;
        residentRequest = pendingReadback = request;
        app.scheduleRetirement();
    }

    private void discardNew(boolean reuse, int nextTexture, int nextProgram) {
        if (!reuse) deleteTexture(nextTexture);
        if (nextProgram != 0 && nextProgram != program) glDeleteProgram(nextProgram);
    }

    private void reject(ResourceSwitchActivity.Request request, String reason) {
        trace("reject", request, "reason=" + reason + " retained="
                + (residentRequest == null ? "none" : residentRequest.scene()));
        app.presented(request, "Rejected " + request.scene(), false);
    }

    private int upload(ResourceSwitchActivity.Request request, ResourceAsset asset) {
        long start = SystemClock.elapsedRealtimeNanos();
        int[] name = new int[1];
        glGenTextures(1, name, 0);
        glBindTexture(GL_TEXTURE_2D, name[0]);
        glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA8, asset.width(), asset.height());
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
        ByteBuffer pixels = ByteBuffer.allocateDirect(asset.rgba().length);
        pixels.put(asset.rgba()).flip();
        glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, asset.width(), asset.height(), GL_RGBA, GL_UNSIGNED_BYTE, pixels);
        int error = glGetError();
        trace("upload", request, "texture=" + name[0] + " bytes=" + asset.rgba().length
                + " error=" + error + " ns=" + (SystemClock.elapsedRealtimeNanos() - start));
        if (error != GL_NO_ERROR) {
            deleteTexture(name[0]);
            return 0;
        }
        return name[0];
    }

    private int programFor(ResourceSwitchActivity.Request request) {
        // Inject only a mismatched metadata token to exercise source fallback.
        String cachedKey = request.staleShader() ? "old-driver-key" : programKey;
        if (program != 0 && driverKey.equals(cachedKey)) {
            trace("shader_cache_hit", request, "program=" + program);
            return program;
        }
        if (cachedKey != null) trace("shader_cache_rejected", request, "reason=driver_or_source_key");
        long start = SystemClock.elapsedRealtimeNanos();
        int vertex = compile(GL_VERTEX_SHADER, VERTEX);
        int fragment = compile(GL_FRAGMENT_SHADER, FRAGMENT);
        trace("compile", request, "pass=" + (vertex != 0 && fragment != 0)
                + " ns=" + (SystemClock.elapsedRealtimeNanos() - start));
        int created = 0;
        if (vertex != 0 && fragment != 0) {
            start = SystemClock.elapsedRealtimeNanos();
            created = glCreateProgram();
            glAttachShader(created, vertex);
            glAttachShader(created, fragment);
            glLinkProgram(created);
            int[] linked = new int[1];
            glGetProgramiv(created, GL_LINK_STATUS, linked, 0);
            if (linked[0] == 0) {
                glDeleteProgram(created);
                created = 0;
            }
            trace("link", request, "source_fallback=" + (cachedKey != null) + " pass=" + (created != 0)
                    + " ns=" + (SystemClock.elapsedRealtimeNanos() - start));
        }
        if (fragment != 0) glDeleteShader(fragment);
        if (vertex != 0) glDeleteShader(vertex);
        return created;
    }

    private static int compile(int type, String source) {
        int shader = glCreateShader(type);
        glShaderSource(shader, source);
        glCompileShader(shader);
        int[] status = new int[1];
        glGetShaderiv(shader, GL_COMPILE_STATUS, status, 0);
        if (status[0] != 0) return shader;
        glDeleteShader(shader);
        return 0;
    }

    @Override public void onDrawFrame(GL10 ignored) {
        if (!app.isActive(contextSession)) return;
        glClearColor(0, 0, 0, 1);
        glClear(GL_COLOR_BUFFER_BIT);
        if (texture != 0 && program != 0) {
            glUseProgram(program);
            glActiveTexture(GL_TEXTURE0);
            glBindTexture(GL_TEXTURE_2D, texture);
            glDrawArrays(GL_TRIANGLES, 0, 3);
            if (pendingReadback != null) {
                ResourceSwitchActivity.Request request = pendingReadback;
                pendingReadback = null;
                oracle.clear();
                glReadPixels(width / 2, height / 2, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, oracle);
                int r = oracle.get(0) & 255, g = oracle.get(1) & 255, b = oracle.get(2) & 255, a = oracle.get(3) & 255;
                int error = glGetError();
                boolean pass = error == GL_NO_ERROR && near(r, resident.red()) && near(g, resident.green())
                        && near(b, resident.blue()) && near(a, resident.alpha());
                trace("visible", request, "rgba=" + r + "," + g + "," + b + "," + a
                        + " error=" + error + " pass=" + pass + " texture=" + texture);
                if (pass) trace("interactive", request, "");
                app.presented(request, pass ? "Visible " + request.scene() : "Readback failed", pass);
            }
        }
        drainRetired();
    }

    private static boolean near(int a, int b) { return Math.abs(a - b) <= 1; }

    private void drainRetired() {
        Iterator<Retired> items = retired.iterator();
        while (items.hasNext()) {
            Retired item = items.next();
            int status = glClientWaitSync(item.fence(), 0, 0);
            if (status == GL_ALREADY_SIGNALED || status == GL_CONDITION_SATISFIED) {
                glDeleteSync(item.fence());
                deleteTexture(item.texture());
                trace("retired", item.owner(), "texture=" + item.texture() + " wait=" + status
                        + " error=" + glGetError());
                items.remove();
            } else if (status == GL_WAIT_FAILED) {
                quarantined++;
                trace("retire_wait_failed", item.owner(), "error=" + glGetError());
                items.remove(); // Keep quarantined names until this context is destroyed.
            }
        }
        if (!retired.isEmpty()) app.scheduleRetirement();
    }

    private static void deleteTexture(int name) { glDeleteTextures(1, new int[]{name}, 0); }
}
