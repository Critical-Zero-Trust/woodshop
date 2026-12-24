"""Local check of the two launch grip figures in the question. No API call.

Units: torque N*m (from ft-lb), radius m, force N, mass kg, grip coefficient (no unit).
"""
G, FTLB = 9.81, 1.35582
torque = 500 * FTLB * 3.0 * 3.5 * 0.85                 # at the driven wheels
free_radius = (19 * 0.0254 + 2 * 0.40 * 0.275) / 2     # 275/40R19, unloaded
weight, rear_share, h_over_l = 1800 * G, 0.5, 0.55 / 2.8

for label, radius in (("unloaded radius", free_radius), ("97% loaded radius", 0.97 * free_radius)):
    force = torque / radius
    print(f"{label}: r={radius:.4f} m  force={force:.0f} N  "
          f"AWD mu={force / weight:.3f}  RWD mu={force / (weight * rear_share + force * h_over_l):.3f}")
force = torque / (0.97 * free_radius)
for share in (0.5, 760 / 1800):
    print(f"rear share {share:.3f} (97% radius): RWD mu={force / (weight * share + force * h_over_l):.3f}")
