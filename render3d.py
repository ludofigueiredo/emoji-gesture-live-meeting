"""Rendu 3D d'un modèle (maillage) orienté comme la main, avec fond transparent.

- Modèle : fichier .glb/.gltf/.obj (trimesh) ou pouce levé généré par le code (maillage réel).
- Rendu : OpenGL hors écran (moderngl), antialiasing 4x, éclairage + reflet.
- Orientation : calculée en 3D à partir des points `hand_world_landmarks` de MediaPipe.
"""
import numpy as np
import trimesh
import moderngl

VERT = """
#version 330
uniform mat4 mvp;
uniform mat3 nrm;
in vec3 in_pos;
in vec3 in_normal;
in vec3 in_color;
out vec3 v_n;
out vec3 v_c;
void main() {
    v_n = nrm * in_normal;
    v_c = in_color;
    gl_Position = mvp * vec4(in_pos, 1.0);
}
"""

FRAG = """
#version 330
in vec3 v_n;
in vec3 v_c;
out vec4 f_color;
void main() {
    vec3 n = normalize(v_n);
    if (!gl_FrontFacing) n = -n;
    vec3 key  = normalize(vec3(-0.5, 0.7, 0.8));
    vec3 fill = normalize(vec3(0.8, -0.2, 0.4));
    float diff = 0.55 * max(dot(n, key), 0.0) + 0.2 * max(dot(n, fill), 0.0);
    vec3 h = normalize(key + vec3(0.0, 0.0, 1.0));
    float spec = 0.35 * pow(max(dot(n, h), 0.0), 40.0);
    float rim = 0.15 * pow(1.0 - max(n.z, 0.0), 3.0);
    vec3 col = v_c * (0.38 + diff) + vec3(spec + rim);
    f_color = vec4(clamp(col, 0.0, 1.0), 1.0);
}
"""


# ---------- Modèles ----------
def _tint(mesh, rgb):
    mesh.visual = trimesh.visual.ColorVisuals(mesh, vertex_colors=np.tile(list(rgb) + [255], (len(mesh.vertices), 1)))
    return mesh


def _ellipsoid(center, radii, rgb):
    m = trimesh.creation.icosphere(subdivisions=4)
    m.apply_scale(radii)
    m.apply_translation(center)
    return _tint(m, rgb)


def _capsule(p0, p1, radius, rgb):
    p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
    d = p1 - p0
    length = float(np.linalg.norm(d))
    m = trimesh.creation.capsule(height=length, radius=radius, count=[24, 24])
    # la capsule trimesh est centrée sur l'origine, axe Z
    T = trimesh.geometry.align_vectors([0, 0, 1], d / length)
    T[:3, 3] = (p0 + p1) / 2
    m.apply_transform(T)
    return _tint(m, rgb)


def thumbs_up_mesh():
    """Pouce levé : poing (paume + 4 doigts repliés) + pouce dressé. Axe Y = vers le haut, +Z = face visible."""
    skin = (255, 200, 45)
    knuckle = (255, 178, 40)
    parts = [
        _ellipsoid((-0.10, -0.25, -0.06), (0.54, 0.68, 0.42), skin),            # paume / poing
        _capsule((0.02, -0.80, -0.06), (0.02, -1.05, -0.06), 0.31, skin),       # poignet
        _capsule((-0.24, -0.15, 0.00), (-0.26, 0.30, 0.03), 0.23, skin),        # base du pouce (dans le poing)
        _capsule((-0.26, 0.30, 0.03), (-0.22, 0.84, 0.05), 0.20, skin),         # pouce dressé
    ]
    for i, y in enumerate((-0.02, -0.25, -0.48, -0.70)):                        # 4 doigts repliés
        parts.append(_capsule((0.05, y, 0.30), (0.36 - 0.03 * i, y, 0.30), 0.115, knuckle))
    return trimesh.util.concatenate(parts)


def load_mesh(path=None):
    if not path:
        return thumbs_up_mesh()
    mesh = trimesh.load(path, force="mesh")
    if hasattr(mesh.visual, "to_color"):
        mesh.visual = mesh.visual.to_color()
    return mesh


# ---------- Orientation de la main ----------
def hand_rotation(world_lms, label, flip=False):
    """Matrice 3x3 (colonnes = axes X, Y, Z du modèle exprimés dans le repère caméra OpenGL).
    Y : du poignet vers la base du majeur ; X : travers de la paume ; Z : face de la paume.
    MediaPipe suppose une image miroir : sur un flux non miroir, le libellé est inversé."""
    p = lambda i: np.array([world_lms[i].x, -world_lms[i].y, -world_lms[i].z])  # x droite, y haut, z vers la caméra
    up = p(9) - p(0)
    across = p(5) - p(17)
    if (label == "Right") != flip:  # main gauche réelle (libellé inversé) : on retourne le travers
        across = -across
    up /= np.linalg.norm(up) + 1e-9
    across -= up * np.dot(across, up)
    across /= np.linalg.norm(across) + 1e-9
    z = np.cross(across, up)
    return np.stack([across, up, z], axis=1)


def roll_only(R):
    """Ne garde que l'inclinaison de la main dans le plan de l'image : le modèle reste face à la caméra."""
    ux, uy = R[0, 1], R[1, 1]
    t = np.arctan2(-ux, uy)
    c, s = np.cos(t), np.sin(t)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def _orthonormalize(R):
    u, _, vt = np.linalg.svd(R)
    R = u @ vt
    if np.linalg.det(R) < 0:
        u[:, -1] *= -1
        R = u @ vt
    return R


class RotationSmoother:
    def __init__(self, alpha=0.5):
        self.alpha, self.R = alpha, None

    def update(self, R):
        self.R = R if self.R is None else _orthonormalize(self.alpha * R + (1 - self.alpha) * self.R)
        return self.R

    def reset(self):
        self.R = None


# ---------- Rendu ----------
class Renderer3D:
    def __init__(self, mesh, size=320, model_rot_deg=(0, 0, 0)):
        self.size = size
        self.ctx = moderngl.create_standalone_context()
        self.prog = self.ctx.program(vertex_shader=VERT, fragment_shader=FRAG)

        verts = np.asarray(mesh.vertices, dtype=np.float64)
        verts = verts - (verts.max(0) + verts.min(0)) / 2
        verts = verts / np.linalg.norm(verts, axis=1).max() * 0.95   # tient dans une sphère de rayon 0.95
        normals = np.asarray(mesh.vertex_normals, dtype=np.float32)
        colors = np.asarray(mesh.visual.vertex_colors, dtype=np.float32)[:, :3] / 255.0
        data = np.hstack([verts.astype(np.float32), normals, colors]).astype("f4")
        self.vbo = self.ctx.buffer(data.tobytes())
        self.ibo = self.ctx.buffer(np.asarray(mesh.faces, dtype="i4").tobytes())
        self.vao = self.ctx.vertex_array(self.prog, [(self.vbo, "3f 3f 3f", "in_pos", "in_normal", "in_color")],
                                         index_buffer=self.ibo)

        s = size
        self.fbo_ms = self.ctx.framebuffer(self.ctx.renderbuffer((s, s), 4, samples=4),
                                           self.ctx.depth_renderbuffer((s, s), samples=4))
        self.fbo = self.ctx.framebuffer(self.ctx.renderbuffer((s, s), 4))
        self.bg = tuple(colors.mean(axis=0))
        rx, ry, rz = np.radians(model_rot_deg)
        cx, sx, cy, sy, cz, sz = np.cos(rx), np.sin(rx), np.cos(ry), np.sin(ry), np.cos(rz), np.sin(rz)
        Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
        Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
        Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
        self.R_offset = Rz @ Ry @ Rx

    def render(self, R):
        """R : rotation 3x3 (repère caméra). Retourne une image BGRA (size, size, 4) uint8, fond transparent."""
        M = R @ self.R_offset
        self.prog["nrm"].write(M.T.astype("f4").tobytes())           # (GLSL : colonnes, donc transposée)
        mvp = np.eye(4)
        mvp[:3, :3] = M
        mvp[2, :] *= -0.5                                            # projection orthographique, z dans [-1, 1]
        self.prog["mvp"].write(mvp.T.astype("f4").tobytes())
        self.fbo_ms.use()
        self.ctx.clear(*self.bg, 0.0)   # couleur moyenne du modèle, alpha 0 : bords antialiasés sans liseré
        self.ctx.enable(moderngl.DEPTH_TEST)
        self.vao.render()
        self.ctx.copy_framebuffer(self.fbo, self.fbo_ms)
        raw = np.frombuffer(self.fbo.read(components=4), dtype=np.uint8).reshape(self.size, self.size, 4)
        return np.ascontiguousarray(raw[::-1, :, [2, 1, 0, 3]])      # origine en bas -> haut ; RGBA -> BGRA
