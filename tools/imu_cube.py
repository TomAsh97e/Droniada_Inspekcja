#!/usr/bin/env python3
"""Etap 1: prostopadłościan 3D obracany przez całkowanie żyroskopu MPU6050.

  python tools/imu_cube.py

- Orientacja = całka z prędkości kątowej żyroskopu (kwaterniony), BEZ korekcji
  akcelerometrem i kompasem — ta będzie w etapie 3, więc bryła powoli dryfuje.
- Start i klawisz r: przechylenie bryły ustawiane z akcelerometru, kurs = 0.
- Przez pierwsze 2 s nie ruszaj płytki (pomiar biasu żyroskopu).
- Strzałki na bryle: osie czujnika X (czerwona), Y (zielona), Z (niebieska).
Klawisze: r — wyzeruj orientację, b — bias z ostatnich 2 s, q — wyjście.
Widok można obracać myszą.
"""
import argparse
import os
import sys
from collections import deque

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import imu  # noqa: E402

# Wymiary bryły ~ proporcje modułu GY-521: X wzdłuż krótszego boku (16 mm),
# Y wzdłuż rzędu pinów (21 mm), grubość 3 mm — zgodnie z nadrukiem na module
BOX = np.array([1.6, 2.1, 0.3]) / 2
BIAS_TIME_S = 2.0


# ---------- kwaterniony: q = [w, x, y, z], obrót z układu czujnika do świata ----------

def q_mul(a, b):
    w1, x1, y1, z1 = a
    w2, x2, y2, z2 = b
    return np.array([w1*w2 - x1*x2 - y1*y2 - z1*z2,
                     w1*x2 + x1*w2 + y1*z2 - z1*y2,
                     w1*y2 - x1*z2 + y1*w2 + z1*x2,
                     w1*z2 + x1*y2 - y1*x2 + z1*w2])


def q_to_mat(q):
    w, x, y, z = q
    return np.array([[1 - 2*(y*y + z*z), 2*(x*y - w*z),     2*(x*z + w*y)],
                     [2*(x*y + w*z),     1 - 2*(x*x + z*z), 2*(y*z - w*x)],
                     [2*(x*z - w*y),     2*(y*z + w*x),     1 - 2*(x*x + y*y)]])


def q_integrate(q, omega_rad_s, dt):
    """q ⊗ exp(ω·dt/2): dokładny obrót o stałej prędkości przez dt."""
    rate = np.linalg.norm(omega_rad_s)
    if rate * dt < 1e-12:
        return q
    half = 0.5 * rate * dt
    dq = np.concatenate(([np.cos(half)], np.sin(half) * omega_rad_s / rate))
    q = q_mul(q, dq)
    return q / np.linalg.norm(q)


def q_from_gravity(acc):
    """Kwaternion przechylenia: kierunek 'w górę' z akcelerometru -> oś Z świata, kurs 0."""
    up = acc / np.linalg.norm(acc)          # akcelerometr w spoczynku wskazuje w górę
    z = np.array([0.0, 0.0, 1.0])
    c = float(np.dot(up, z))
    axis = np.cross(up, z)
    s = np.linalg.norm(axis)
    if s < 1e-9:                             # równoległe albo przeciwne
        return np.array([1.0, 0, 0, 0]) if c > 0 else np.array([0.0, 1, 0, 0])
    angle = np.arctan2(s, c)
    return np.concatenate(([np.cos(angle / 2)], np.sin(angle / 2) * axis / s))


def q_to_euler_deg(q):
    """roll (X), pitch (Y), yaw (Z) w stopniach, konwencja ZYX."""
    w, x, y, z = q
    roll = np.arctan2(2*(w*x + y*z), 1 - 2*(x*x + y*y))
    pitch = np.arcsin(np.clip(2*(w*y - z*x), -1, 1))
    yaw = np.arctan2(2*(w*z + x*y), 1 - 2*(y*y + z*z))
    return np.degrees([roll, pitch, yaw])


def box_faces(R):
    """6 ścian prostopadłościanu po obrocie R (lista 6 × 4 wierzchołki)."""
    sx, sy, sz = BOX
    v = np.array([[-sx, -sy, -sz], [sx, -sy, -sz], [sx, sy, -sz], [-sx, sy, -sz],
                  [-sx, -sy, sz], [sx, -sy, sz], [sx, sy, sz], [-sx, sy, sz]]) @ R.T
    idx = [[4, 5, 6, 7],   # +Z (góra, strona z elementami)
           [0, 3, 2, 1],   # −Z
           [1, 2, 6, 5],   # +X
           [0, 4, 7, 3],   # −X
           [3, 7, 6, 2],   # +Y
           [0, 1, 5, 4]]   # −Y
    return [v[i] for i in idx]


FACE_COLORS = ["#4c72b0", "#2a3f66", "#d65f5f", "#8c3a3a", "#55a868", "#2f5e3a"]


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-p", "--port", default=imu.default_port())
    args = ap.parse_args()

    import matplotlib
    matplotlib.use("TkAgg")
    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection

    s = imu.ImuStream(args.port)
    st = s.status()
    print("Status:", st.get("i2c"), "who=" + st.get("who", "?"), "imu=" + st.get("imu", "?"))
    s.start()

    hist = deque(maxlen=600)                  # ostatnie ~3 s próbek
    state = {"q": None, "bias": np.zeros(3), "bias_set": False, "t_prev": None,
             "t0": None, "reset": False}

    fig = plt.figure(figsize=(9, 8))
    fig.canvas.manager.set_window_title("MPU6050 — orientacja z żyroskopu")
    ax = fig.add_subplot(111, projection="3d")
    lim = 1.6
    ax.set_xlim(-lim, lim)
    ax.set_ylim(-lim, lim)
    ax.set_zlim(-lim, lim)
    ax.set_box_aspect((1, 1, 1))
    ax.set_xlabel("świat X")
    ax.set_ylabel("świat Y")
    ax.set_zlabel("świat Z (w górę)")
    ax.view_init(elev=22, azim=-55)

    poly = Poly3DCollection(box_faces(np.eye(3)), facecolors=FACE_COLORS,
                            edgecolors="k", linewidths=0.8, alpha=0.9)
    ax.add_collection3d(poly)
    axes_lines = [ax.plot([0, 0], [0, 0], [0, 0], c, lw=3)[0]
                  for c in ("#d62728", "#2ca02c", "#1f77b4")]
    axes_lbl = [ax.text(0, 0, 0, n, color=c, fontsize=12, weight="bold")
                for n, c in zip("XYZ", ("#d62728", "#2ca02c", "#1f77b4"))]
    info = fig.text(0.02, 0.97, "", va="top", family="monospace", fontsize=10)
    fig.text(0.02, 0.02, "r = wyzeruj orientację   b = bias (nieruchomo)   q = wyjście",
             fontsize=9)

    def on_key(ev):
        if ev.key == "r":
            state["reset"] = True
        elif ev.key == "b" and len(hist) > 50:
            d = np.array(hist)
            last = d[d[:, imu.T] > d[-1, imu.T] - 2.0]
            state["bias"] = last[:, [imu.GX, imu.GY, imu.GZ]].mean(axis=0)
            state["reset"] = True
        elif ev.key == "q":
            plt.close(fig)

    fig.canvas.mpl_connect("key_press_event", on_key)

    def update(_):
        new = s.read()
        while s.ser.in_waiting:
            more = s.read()
            if len(more):
                new = np.vstack([new, more]) if len(new) else more
        if len(new) == 0:
            return []
        if state["t0"] is None:
            state["t0"] = new[0, imu.T]
        for row in new:
            hist.append(row)

        d = np.array(hist)
        t_rel = d[-1, imu.T] - state["t0"]
        if not state["bias_set"]:
            if t_rel < BIAS_TIME_S:
                info.set_text(f"NIE RUSZAJ płytki — pomiar biasu ({BIAS_TIME_S - t_rel:.1f} s)")
                state["t_prev"] = d[-1, imu.T]
                return []
            first = d[d[:, imu.T] < state["t0"] + BIAS_TIME_S]
            state["bias"] = first[:, [imu.GX, imu.GY, imu.GZ]].mean(axis=0)
            state["bias_set"] = True
            state["reset"] = True

        if state["reset"] or state["q"] is None:
            acc = d[-20:, [imu.AX, imu.AY, imu.AZ]].mean(axis=0)
            state["q"] = q_from_gravity(acc)
            state["t_prev"] = d[-1, imu.T]
            state["reset"] = False
        else:
            q = state["q"]
            for row in new:
                dt = row[imu.T] - state["t_prev"]
                state["t_prev"] = row[imu.T]
                if 0 < dt < 0.1:
                    w = np.radians(row[[imu.GX, imu.GY, imu.GZ]] - state["bias"])
                    q = q_integrate(q, w, dt)
            state["q"] = q

        R = q_to_mat(state["q"])
        poly.set_verts(box_faces(R))
        for i in range(3):
            tip = R[:, i] * 1.4
            axes_lines[i].set_data_3d([0, tip[0]], [0, tip[1]], [0, tip[2]])
            axes_lbl[i].set_position_3d(tip * 1.08)

        roll, pitch, yaw = q_to_euler_deg(state["q"])
        acc_now = d[-1, [imu.AX, imu.AY, imu.AZ]]
        b = state["bias"]
        info.set_text(f"roll  {roll:+7.1f}°   pitch {pitch:+7.1f}°   yaw {yaw:+7.1f}°\n"
                      f"żyro  {d[-1, imu.GX]:+7.1f} {d[-1, imu.GY]:+7.1f} {d[-1, imu.GZ]:+7.1f} °/s\n"
                      f"akcel {acc_now[0]:+6.2f} {acc_now[1]:+6.2f} {acc_now[2]:+6.2f} g\n"
                      f"bias  {b[0]:+.2f} {b[1]:+.2f} {b[2]:+.2f} °/s   zgubione {s.gaps}")
        return []

    _anim = FuncAnimation(fig, update, interval=40, cache_frame_data=False)  # noqa: F841
    try:
        plt.show()
    finally:
        s.close()


if __name__ == "__main__":
    main()
