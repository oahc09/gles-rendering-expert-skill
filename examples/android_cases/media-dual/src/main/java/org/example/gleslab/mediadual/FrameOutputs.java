package org.example.gleslab.mediadual;

import android.graphics.SurfaceTexture;
import android.opengl.EGLConfig;
import android.opengl.EGLContext;
import android.opengl.EGLDisplay;
import android.opengl.EGLExt;
import android.opengl.EGLSurface;
import android.view.Surface;

import java.nio.ByteBuffer;

import static android.opengl.EGL14.*;
import static android.opengl.GLES11Ext.GL_TEXTURE_EXTERNAL_OES;
import static android.opengl.GLES30.*;

/** One EGL owner for the external texture, preview, and encoder window. */
final class FrameOutputs implements AutoCloseable {
    private static final int EGL_RECORDABLE_ANDROID = 0x3142;
    private static final String VERTEX = """
            #version 300 es
            out vec2 q;
            void main(){
                q=vec2((gl_VertexID<<1)&2,gl_VertexID&2);
                gl_Position=vec4(q*2.0-1.0,0,1);
            }
            """;
    private static final String FRAGMENT = """
            #version 300 es
            #extension GL_OES_EGL_image_external_essl3 : require
            precision highp float;
            in vec2 q;
            uniform samplerExternalOES image;
            uniform mat4 textureTransform;
            uniform int marker;
            out vec4 color;
            void main(){
                vec4 sampleColor=texture(image,(textureTransform*vec4(q,0,1)).xy);
                color=marker<0 ? sampleColor : vec4(sampleColor.bgr,1);
                if(marker>=0 && q.y<0.15){
                    if(q.x<0.12) color=vec4(1,0,1,1);
                    else {
                        int bit=clamp(int(floor((q.x-0.12)/0.11)),0,7);
                        color=vec4(vec3(float((marker>>bit)&1)),1);
                    }
                }
            }
            """;

    private EGLDisplay display = EGL_NO_DISPLAY;
    private EGLContext context = EGL_NO_CONTEXT;
    private EGLSurface parking = EGL_NO_SURFACE;
    private EGLSurface preview = EGL_NO_SURFACE;
    private EGLConfig config;
    private int program;
    private int markerLocation;
    private int transformLocation;
    private final ByteBuffer pixel = ByteBuffer.allocateDirect(4);

    FrameOutputs(Surface window) {
        try {
            display = eglGetDisplay(EGL_DEFAULT_DISPLAY);
            require(display != EGL_NO_DISPLAY && eglInitialize(display, new int[2], 0, new int[2], 0),
                    "eglInitialize");
            int[] caps = {EGL_RENDERABLE_TYPE, 0x40, EGL_SURFACE_TYPE, EGL_WINDOW_BIT | EGL_PBUFFER_BIT,
                    EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 8,
                    EGL_RECORDABLE_ANDROID, 1, EGL_NONE};
            EGLConfig[] configs = new EGLConfig[1];
            int[] count = new int[1];
            require(eglChooseConfig(display, caps, 0, configs, 0, 1, count, 0) && count[0] == 1,
                    "recordable GLES config");
            config = configs[0];
            context = eglCreateContext(display, config, EGL_NO_CONTEXT,
                    new int[]{EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE}, 0);
            require(context != EGL_NO_CONTEXT, "eglCreateContext");
            parking = eglCreatePbufferSurface(display, config, new int[]{EGL_WIDTH, 1, EGL_HEIGHT, 1, EGL_NONE}, 0);
            require(parking != EGL_NO_SURFACE, "eglCreatePbufferSurface");
            preview = window(window);
            park();
            require(hasExtension("GL_OES_EGL_image_external_essl3"), "external OES ESSL3");
            int vs = compile(GL_VERTEX_SHADER, VERTEX);
            int fs = compile(GL_FRAGMENT_SHADER, FRAGMENT);
            program = glCreateProgram();
            glAttachShader(program, vs);
            glAttachShader(program, fs);
            glLinkProgram(program);
            glDeleteShader(vs);
            glDeleteShader(fs);
            int[] result = new int[1];
            glGetProgramiv(program, GL_LINK_STATUS, result, 0);
            if (result[0] == 0) throw new IllegalStateException(glGetProgramInfoLog(program));
            markerLocation = glGetUniformLocation(program, "marker");
            transformLocation = glGetUniformLocation(program, "textureTransform");
        } catch (RuntimeException error) {
            Cleanup.preserving(error, this::close);
            throw error;
        }
    }

    private static boolean hasExtension(String token) {
        int[] count = new int[1];
        glGetIntegerv(GL_NUM_EXTENSIONS, count, 0);
        for (int i = 0; i < count[0]; i++) if (token.equals(glGetStringi(GL_EXTENSIONS, i))) return true;
        return false;
    }

    int externalTexture() {
        park();
        int[] texture = new int[1];
        glGenTextures(1, texture, 0);
        glBindTexture(GL_TEXTURE_EXTERNAL_OES, texture[0]);
        glTexParameteri(GL_TEXTURE_EXTERNAL_OES, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_EXTERNAL_OES, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_EXTERNAL_OES, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_EXTERNAL_OES, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        glCheck("external texture");
        return texture[0];
    }

    void releaseInput(SurfaceTexture consumer, int texture) {
        Cleanup.all(consumer::release, () -> {
            // Never issue GL deletion on a context that could not be made current.
            park();
            glDeleteTextures(1, new int[]{texture}, 0);
        });
    }

    EGLSurface window(Surface surface) {
        EGLSurface result = eglCreateWindowSurface(display, config, surface, new int[]{EGL_NONE}, 0);
        require(result != EGL_NO_SURFACE, "eglCreateWindowSurface");
        return result;
    }

    void destroyWindow(EGLSurface surface) {
        // Even if the context can't be parked, destroy the EGL window; a
        // still-current surface may be marked for destruction by EGL.
        Cleanup.all(this::park, () -> require(eglDestroySurface(display, surface), "eglDestroySurface"));
    }

    String preview(int texture, float[] transform, int marker, int width, int height,
                   boolean sample, boolean readRecording) {
        draw(preview, texture, transform, marker, width, height);
        String color = "-";
        if (sample) {
            pixel.clear();
            glReadPixels(readRecording ? width / 16 : width / 4,
                    readRecording ? height / 14 : height / 2, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, pixel);
            glCheck("preview sample");
            color = (pixel.get(0) & 255) + "," + (pixel.get(1) & 255) + ","
                    + (pixel.get(2) & 255) + "," + (pixel.get(3) & 255);
        }
        require(eglSwapBuffers(display, preview), "preview swap");
        return color;
    }

    void encode(EGLSurface encoder, int texture, float[] transform, int marker, int width, int height, long ptsUs) {
        draw(encoder, texture, transform, marker, width, height);
        require(EGLExt.eglPresentationTimeANDROID(display, encoder, ptsUs * 1_000), "encoder timestamp");
        require(eglSwapBuffers(display, encoder), "encoder swap");
    }

    private void draw(EGLSurface surface, int texture, float[] transform, int marker, int width, int height) {
        require(eglMakeCurrent(display, surface, surface, context), "draw make current");
        glViewport(0, 0, width, height);
        glUseProgram(program);
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_EXTERNAL_OES, texture);
        glUniformMatrix4fv(transformLocation, 1, false, transform, 0);
        glUniform1i(markerLocation, marker);
        glDrawArrays(GL_TRIANGLES, 0, 3);
        glCheck("draw");
    }

    void park() { require(eglMakeCurrent(display, parking, parking, context), "park EGL"); }

    private static int compile(int stage, String text) {
        int shader = glCreateShader(stage);
        glShaderSource(shader, text);
        glCompileShader(shader);
        int[] ok = new int[1];
        glGetShaderiv(shader, GL_COMPILE_STATUS, ok, 0);
        if (ok[0] == 0) throw new IllegalStateException(glGetShaderInfoLog(shader));
        return shader;
    }

    private static void glCheck(String step) {
        int error = glGetError();
        if (error != GL_NO_ERROR) throw new IllegalStateException(step + " gl=" + error);
    }

    private static void require(boolean ok, String step) {
        if (!ok) throw new IllegalStateException(step + " egl=" + Integer.toHexString(eglGetError()));
    }

    @Override public void close() {
        if (display == EGL_NO_DISPLAY) return;
        EGLDisplay oldDisplay = display;
        EGLContext oldContext = context;
        EGLSurface oldPreview = preview;
        EGLSurface oldParking = parking;
        int oldProgram = program;
        display = EGL_NO_DISPLAY;
        context = EGL_NO_CONTEXT;
        preview = EGL_NO_SURFACE;
        parking = EGL_NO_SURFACE;
        program = 0;
        Cleanup.all(() -> {
                    if (oldParking != EGL_NO_SURFACE && oldContext != EGL_NO_CONTEXT && oldProgram != 0) {
                        require(eglMakeCurrent(oldDisplay, oldParking, oldParking, oldContext), "park for release");
                        glDeleteProgram(oldProgram);
                    }
                },
                () -> require(eglMakeCurrent(oldDisplay, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT), "unbind EGL"),
                () -> { if (oldPreview != EGL_NO_SURFACE) require(eglDestroySurface(oldDisplay, oldPreview), "destroy preview"); },
                () -> { if (oldParking != EGL_NO_SURFACE) require(eglDestroySurface(oldDisplay, oldParking), "destroy parking"); },
                () -> { if (oldContext != EGL_NO_CONTEXT) require(eglDestroyContext(oldDisplay, oldContext), "destroy context"); },
                () -> require(eglTerminate(oldDisplay), "terminate EGL"),
                () -> require(eglReleaseThread(), "release EGL thread"));
    }
}
