// SPDX-License-Identifier: MIT
// Reuse the established EGL lifetime and JSON helpers without changing the old harness.
#define main established_harness_main
#include "../../examples/validation/egl_smoke.cpp"
#undef main
#include <GLES2/gl2ext.h>
#include <chrono>

static bool extension_present(const char* token) {
    GLint count = 0;
    glGetIntegerv(GL_NUM_EXTENSIONS, &count);
    for (GLint i = 0; i < count; ++i) {
        const auto* name = reinterpret_cast<const char*>(glGetStringi(GL_EXTENSIONS, static_cast<GLuint>(i)));
        if (name && std::string(name) == token) return true;
    }
    return false;
}

static void timer_probe(bool advertised) {
    std::cout << "{\"timer_query\":{\"advertised\":" << (advertised ? "true" : "false");
    if (!advertised) {
        std::cout << ",\"entrypoints\":null,\"status\":\"NOT_ADVERTISED\",\"elapsed_ns\":null}}\n";
        return;
    }
    const auto generate = reinterpret_cast<PFNGLGENQUERIESEXTPROC>(eglGetProcAddress("glGenQueriesEXT"));
    const auto destroy = reinterpret_cast<PFNGLDELETEQUERIESEXTPROC>(eglGetProcAddress("glDeleteQueriesEXT"));
    const auto begin = reinterpret_cast<PFNGLBEGINQUERYEXTPROC>(eglGetProcAddress("glBeginQueryEXT"));
    const auto end = reinterpret_cast<PFNGLENDQUERYEXTPROC>(eglGetProcAddress("glEndQueryEXT"));
    const auto info = reinterpret_cast<PFNGLGETQUERYIVEXTPROC>(eglGetProcAddress("glGetQueryivEXT"));
    const auto available = reinterpret_cast<PFNGLGETQUERYOBJECTUIVEXTPROC>(
        eglGetProcAddress("glGetQueryObjectuivEXT"));
    const auto result = reinterpret_cast<PFNGLGETQUERYOBJECTUI64VEXTPROC>(
        eglGetProcAddress("glGetQueryObjectui64vEXT"));
    if (!(generate && destroy && begin && end && info && available && result)) {
        std::cout << ",\"entrypoints\":false,\"status\":\"MISSING_ENTRYPOINT\",\"elapsed_ns\":null}}\n";
        return;
    }
    GLint bits = 0;
    info(GL_TIME_ELAPSED_EXT, GL_QUERY_COUNTER_BITS_EXT, &bits);
    GLenum error = glGetError();
    const char* status = error ? "GL_ERROR" : "NO_COUNTER_BITS";
    GLuint ready = 0;
    GLint disjoint = 0;
    GLuint64 elapsed = 0;
    GLuint64 host_window_ns = 0;
    if (!error && bits > 0) {
        GLuint query = 0;
        glGetIntegerv(GL_GPU_DISJOINT_EXT, &disjoint);
        generate(1, &query);
        const auto started = std::chrono::steady_clock::now();
        begin(GL_TIME_ELAPSED_EXT, query);
        glClearColor(0.25f, 0.5f, 0.75f, 1.0f);
        glClear(GL_COLOR_BUFFER_BIT);
        end(GL_TIME_ELAPSED_EXT);
        glFlush();
        error = glGetError();
        // This isolated probe may wait briefly between polls. A renderer should poll on later frames.
        const auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(100);
        while (!error && !ready && std::chrono::steady_clock::now() < deadline) {
            available(query, GL_QUERY_RESULT_AVAILABLE_EXT, &ready);
            error = glGetError();
            if (!ready && !error) std::this_thread::sleep_for(std::chrono::milliseconds(1));
        }
        if (!error && ready) result(query, GL_QUERY_RESULT_EXT, &elapsed);
        host_window_ns = static_cast<GLuint64>(std::chrono::duration_cast<std::chrono::nanoseconds>(
            std::chrono::steady_clock::now() - started).count());
        glGetIntegerv(GL_GPU_DISJOINT_EXT, &disjoint);
        destroy(1, &query);
        const GLenum cleanup_error = glGetError();
        if (!error) error = cleanup_error;
        if (error) status = "GL_ERROR";
        else if (disjoint) status = "DISJOINT";
        else if (!ready) status = "NOT_READY";
        else status = elapsed <= host_window_ns ? "READY" : "OUTSIDE_MEASURED_WINDOW";
    }
    std::cout << ",\"entrypoints\":true,\"status\":" << quoted(status)
              << ",\"counter_bits\":" << bits << ",\"gl_error\":" << error
              << ",\"host_window_ns\":" << host_window_ns << ",\"elapsed_ns\":";
    if (!error && ready && !disjoint && elapsed <= host_window_ns) std::cout << elapsed;
    else std::cout << "null";
    if (!error && ready && !disjoint && elapsed > host_window_ns) {
        std::cout << ",\"rejected_elapsed_ns\":" << elapsed;
    }
    std::cout << "}}\n";
}

static bool renderable(GLenum format, GLenum type) {
    GLuint t=0,f=0;glGenTextures(1,&t);glBindTexture(GL_TEXTURE_2D,t);
    glTexImage2D(GL_TEXTURE_2D,0,static_cast<GLint>(format),4,4,0,GL_RGBA,type,nullptr);
    const bool allocated=glGetError()==GL_NO_ERROR;
    glGenFramebuffers(1,&f);glBindFramebuffer(GL_FRAMEBUFFER,f);
    glFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,t,0);
    const bool complete=glCheckFramebufferStatus(GL_FRAMEBUFFER)==GL_FRAMEBUFFER_COMPLETE;
    const bool clean=glGetError()==GL_NO_ERROR;
    glBindFramebuffer(GL_FRAMEBUFFER,0);glDeleteFramebuffers(1,&f);glDeleteTextures(1,&t);
    return allocated&&complete&&clean;
}
int main() {
    try {
        EGLSession s;s.open();snapshot(s);
        GLint med[2]={},high[2]={},mp=0,hp=0,ubo=0,binaries=0,maxSamples=0;
        glGetShaderPrecisionFormat(GL_FRAGMENT_SHADER,GL_MEDIUM_FLOAT,med,&mp);
        glGetShaderPrecisionFormat(GL_FRAGMENT_SHADER,GL_HIGH_FLOAT,high,&hp);
        glGetIntegerv(GL_UNIFORM_BUFFER_OFFSET_ALIGNMENT,&ubo);
        glGetIntegerv(GL_NUM_PROGRAM_BINARY_FORMATS,&binaries);
        glGetIntegerv(GL_MAX_SAMPLES,&maxSamples);gl_ok("precision and limits");
        const bool rgba8=renderable(GL_RGBA8,GL_UNSIGNED_BYTE),rgba16=renderable(GL_RGBA16F,GL_HALF_FLOAT);
        std::cout << "{\"extended_probe\":{\"glsl_version\":" << quoted(reinterpret_cast<const char*>(glGetString(GL_SHADING_LANGUAGE_VERSION)))
        << ",\"precision\":{\"fragment_mediump\":{\"range\":["<<med[0]<<","<<med[1]<<"],\"bits\":"<<mp<<"},\"fragment_highp\":{\"range\":["<<high[0]<<","<<high[1]<<"],\"bits\":"<<hp<<"}},"
        << "\"limits\":{\"ubo_offset_alignment\":"<<ubo<<",\"program_binary_format_count\":"<<binaries<<",\"max_samples\":"<<maxSamples<<"},"
        << "\"formats\":{\"RGBA8_fbo\":"<<(rgba8?"true":"false")<<",\"RGBA16F_fbo\":"<<(rgba16?"true":"false")<<"},"
        << "\"function_entries\":{\"eglCreateImageKHR\":"<<(eglGetProcAddress("eglCreateImageKHR")?"true":"false")<<",\"eglGetNativeClientBufferANDROID\":"<<(eglGetProcAddress("eglGetNativeClientBufferANDROID")?"true":"false")<<",\"glEGLImageTargetTexture2DOES\":"<<(eglGetProcAddress("glEGLImageTargetTexture2DOES")?"true":"false")<<"},"
        << "\"runtime_import_probes\":{\"AHardwareBuffer\":null,\"external_texture\":null,\"HDR_display\":null}}}\n";
        const bool advertised = extension_present("GL_EXT_disjoint_timer_query");
        timer_probe(advertised);
        return 0;
    } catch(const std::exception& e) {std::cerr<<e.what()<<'\n';return 1;}
}
