"""Local GPU inference for igv FSRCNNX luma. One single-threaded worker per job."""

from functools import lru_cache
from pathlib import Path
import os
import re
from hashlib import sha256

import cv2
import moderngl as gl
import numpy as np



_MODEL = Path(os.environ.get("FILM_GPU_ROOT", Path(__file__).resolve().parents[1])).resolve() / "glai/fsrcnnx16.glsl"


def _hardware_renderer(name):
    label = name.lower()
    return bool(label.strip()) and not any(
        text in label for text in (
            "llvmpipe", "softpipe", "software", "swiftshader", "swrast", "basic render", "warp"
        )
    )


@lru_cache(maxsize=1)
def _context():
    if Path("/dev/dxg").exists():
        os.environ.setdefault("GALLIUM_DRIVER", "d3d12")
    # EGL device 1 exposes the Gallium D3D12 driver on this Hyper-V guest.
    # Prefer headless rendering so loss of an interactive display cannot stop a job.
    errors = []
    for options in (
        dict(backend="egl", device_index=1),
        dict(backend="egl", device_index=0),
        {},
    ):
        try:
            ctx = gl.create_standalone_context(require=430, **options)
            name = ctx.info["GL_RENDERER"]
            if _hardware_renderer(name):
                return ctx
            errors.append(name)
            ctx.release()
        except Exception as exc:
            errors.append(str(exc))
    raise RuntimeError("Hardware OpenGL 4.3 unavailable: " + ", ".join(errors))


def renderer():
    return _context().info["GL_RENDERER"]


_HEADER = """
#version 430
layout(local_size_x=16,local_size_y=16) in;
layout(rgba16f,binding=0) writeonly uniform image2D dest;
#define pixel ivec2(gl_GlobalInvocationID.xy)
#define fetch(s,d) texelFetch(s,clamp(pixel + ivec2(d),ivec2(0),textureSize(s,0)-1),0)
"""
_MAIN = """
void main(){
   if (any(greaterThanEqual(pixel,imageSize(dest)))) return;
   imageStore(dest,pixel,hook());
}
"""
# FSRCNNX stores the four subpixels in column-major order.
_SHUFFLE = """
#version 430
layout(local_size_x=16,local_size_y=16) in;
layout(r8,binding=0) writeonly uniform image2D dest;
layout(binding=0) uniform sampler2D src;
void main() {
    ivec2 p=ivec2(gl_GlobalInvocationID.xy);
    if (any(greaterThanEqual(p,textureSize(src,0)))) return;
    vec4 values=texelFetch(src,p,0);
    for(int x=0;x<2;x++) for(int y=0;y<2;y++)
        imageStore(dest,2*p+ivec2(x,y),vec4(values[x*2+y]));
}
"""


@lru_cache(maxsize=1)
def _programs():
    """Translate the stock mpv shader's passes and sampling macros to GL compute."""
    ctx = _context()
    passes = []
    model = _MODEL.read_bytes()
    if (
        sha256(model).hexdigest()
        != "d5a24a271e5d9a3f7f7a053b150c460a44c25b3cf7f770857d57cc3a2e1c9965"
    ):
        raise RuntimeError("FSRCNNX model file invalid")
    source = model.decode()
    for block in source.split("//!HOOK LUMA")[1:-1]:
        inputs = re.findall(r"//!BIND (\w+)", block)
        output = re.search(r"//!SAVE (\w+)", block).group(1)
        pre = _HEADER
        for k, key in enumerate(inputs):
            pre += f"layout(binding={k}) uniform sampler2D s{k};\n"
            pre += f"#define {key}_texOff(d) fetch(s{k},d)\n"
        shader = ctx.compute_shader(pre + block[block.index("vec4 hook()") :] + _MAIN)
        passes.append((shader, inputs, output))
    passes.append((ctx.compute_shader(_SHUFFLE), ["SUBCONV1"], "UPSCALED"))
    return passes


@lru_cache(maxsize=2)
def _textures(w, h):
    ctx = _context()
    tex = {"UPSCALED": ctx.texture((w * 2, h * 2), 1)}
    for _, _, out in _programs():
        if out not in tex:
            tex[out] = ctx.texture((w, h), 4, dtype="f2")
    return tex


@lru_cache(maxsize=1)
def _input_texture(w, h):
    return _context().texture((w, h), 1)


def _double(src):
    w, h = src.size
    ctx = _context()
    tex = _textures(w, h)
    tex["LUMA"] = src
    for shader, inputs, out in _programs():
        for k, key in enumerate(inputs):
            tex[key].use(k)
        tex[out].bind_to_image(0, read=False, write=True)
        shader.run((w + 15) // 16, (h + 15) // 16)
        ctx.memory_barrier()
    return tex["UPSCALED"]


def _upscale(frame, size):
    y, cr, cb = cv2.split(cv2.cvtColor(frame, cv2.COLOR_BGR2YCrCb))
    src = _input_texture(*y.shape[::-1])
    src.write(y)
    enhanced = _double(src)
    if size[1] > enhanced.height * 1.25:
        enhanced = _double(enhanced)
    pixels = enhanced.read()
    if _context().error != "GL_NO_ERROR":
        raise RuntimeError("FSRCNNX GPU compute error")
    y = np.frombuffer(pixels, np.uint8).reshape(enhanced.height, enhanced.width)
    if size != y.shape[::-1]:
        y = cv2.resize(
            y,
            size,
            interpolation=cv2.INTER_AREA if size[1] < y.shape[0] else cv2.INTER_CUBIC,
        )
    channels = [
        y,
        cv2.resize(cr, size, interpolation=cv2.INTER_CUBIC),
        cv2.resize(cb, size, interpolation=cv2.INTER_CUBIC),
    ]
    return cv2.cvtColor(cv2.merge(channels), cv2.COLOR_YCrCb2BGR)


def restore(frames, size):
    """Return list of BGR uint8 frames. Supply (width,height) as output size."""
    return [_upscale(frame, size) for frame in frames]
