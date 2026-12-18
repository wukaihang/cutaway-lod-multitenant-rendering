"""WebGL2 体绘制 GLSL ES 3.00 着色器源。

- 顶点：绘制单位立方体的背面，逐片元在物体空间做光线投射。
- 片元：三维纹理采样 + 传递函数 + 前向合成 + 早停；类别量由 JS 侧建 NEAREST
  采样与离散调色板，保证不插值出非法类别。
- 本文件只是着色器源，不经编译即被 Python 驱动静态核验；真实编译需在具备
  WebGL2 的浏览器上下文（由调用方注入 runtime）完成，本任务不冒充 Mac 实测。
"""

VOLUME_VERTEX_GLSL = r"""#version 300 es
precision highp float;

uniform vec3 uScale;
uniform mat4 uViewProj;      // 物体空间 [-0.5,0.5]^3 -> 裁剪空间
in vec3 aPosition;           // 单位立方体顶点，范围 [-0.5,0.5]
out vec3 vObjPos;

void main() {
    vObjPos = aPosition;
    gl_Position = uViewProj * vec4(aPosition * uScale, 1.0);
}
"""

VOLUME_FRAGMENT_GLSL = r"""#version 300 es
precision highp float;
precision highp sampler3D;

in vec3 vObjPos;
out vec4 fragColor;

uniform highp sampler3D uVolume;   // 三维体数据（连续=R32F，类别=R8）
uniform sampler2D uTransfer;       // 256x1 RGBA 传递函数
uniform vec3 uScale;
uniform vec3 uCameraObj;           // 相机在物体空间的位置
uniform float uStep;               // 归一化采样步长
uniform float uAlphaScale;         // 不透明度缩放
uniform vec4 uClipPlane;           // xyz=法向, w=偏移；w 很大表示停用
uniform int uCategorical;          // 1=类别量（离散化到 bin 中心）
uniform int uMaxSteps;

const int MAX_STEPS = 1024;

// 射线与物体空间轴对齐包围盒 [-0.5,0.5]^3 求交，返回 (进入, 离开) 距离。
vec2 intersect_box(vec3 ro, vec3 rd) {
    vec3 inv_rd = 1.0 / rd;
    vec3 t0 = (vec3(-0.5) - ro) * inv_rd;
    vec3 t1 = (vec3( 0.5) - ro) * inv_rd;
    vec3 tsmall = min(t0, t1);
    vec3 tbig = max(t0, t1);
    return vec2(max(max(tsmall.x, tsmall.y), tsmall.z),
                min(min(tbig.x, tbig.y), tbig.z));
}

void main() {
    vec3 ro = uCameraObj;
    vec3 rd = normalize((vObjPos - ro) * uScale) / uScale;
    vec2 hit = intersect_box(ro, rd);
    if (hit.x > hit.y) {
        discard;
    }

    float start = max(hit.x, 0.0);
    vec4 acc = vec4(0.0);  // 预乘 RGB + alpha

    for (int i = 0; i < MAX_STEPS; ++i) {
        if (i >= uMaxSteps) {
            break;
        }
        float dist = start + float(i) * uStep;
        if (dist > hit.y) {
            break;
        }
        vec3 p = ro + rd * dist + 0.5;  // 纹理坐标 [0,1]^3
        if (dot(p - 0.5, uClipPlane.xyz) > uClipPlane.w) {
            continue;                   // 剖切：丢弃半空间
        }

        float s = texture(uVolume, p).r;
        if (uCategorical == 1) {
            // 类别量：吸附到 8-bit bin 中心，只做最近邻调色，禁止插值出新类别。
            s = (floor(s * 255.0) + 0.5) / 255.0;
        }
        vec4 c = texture(uTransfer, vec2(clamp(s, 0.0, 1.0), 0.5));
        float a = clamp(c.a * uAlphaScale, 0.0, 1.0);
        if (a <= 0.003) {
            continue;
        }
        acc.rgb += (1.0 - acc.a) * a * c.rgb;
        acc.a += (1.0 - acc.a) * a;
        if (acc.a >= 0.98) {
            break;                      // 前向合成早停
        }
    }

    if (acc.a <= 0.002) {
        discard;
    }
    fragColor = vec4(acc.rgb, acc.a);
}
"""

# 静态核验所需的关键构造，缺任一即视为预览资产不完整（fail closed）。
REQUIRED_GL_TOKENS = {
    "shader_version": "#version 300 es",
    "sampler3d": "sampler3D",
    "tex_image_3d": "texImage3D",
    "webgl2_context": 'getContext("webgl2"',
    "draw_arrays": "drawArrays",
    "presentation_proxy": "performance.now",
    "event_hook": "onEvent",
}
