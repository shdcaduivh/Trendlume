async ({ w, h, shots, frames, levels, background }) => {
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d"),
    unit = Math.min(w, h),
    tau = Math.PI * 2;
  const bg = new Image();
  if (background) {
    bg.src = background;
    await bg.decode();
  }
  function dot(x, y, r, c, ry = r) {
    ctx.fillStyle = c;
    ctx.beginPath();
    ctx.ellipse(x, y, r, ry, 0, 0, tau);
    ctx.fill();
  }
  function label(str, y, size, color) {
    ctx.fillStyle = color;
    ctx.font = "600 " + size + "px system-ui,sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(str, 0, y, w * 0.87);
  }
  window.draw = (i) => {
    const a = (i * shots.length) / frames,
      index = Math.floor(a),
      s = shots[index],
      t = a - index;
    const accent = s.color,
      time = i / 24,
      enter = 1 - Math.pow(1 - Math.min(t * 5, 1), 3);
    const shade = ctx.createRadialGradient(
      w * 0.5,
      h * 0.3,
      0,
      w * 0.5,
      h * 0.35,
      h,
    );
    shade.addColorStop(0, "#233555");
    shade.addColorStop(1, "#060e1b");
    ctx.fillStyle = shade;
    ctx.fillRect(0, 0, w, h);
    if (background) {
      const scale = Math.max(w / bg.width, h / bg.height);
      ctx.drawImage(
        bg,
        (w - bg.width * scale) / 2,
        (h - bg.height * scale) / 2,
        bg.width * scale,
        bg.height * scale,
      );
      ctx.fillStyle = "#071424aa";
      ctx.fillRect(0, 0, w, h);
    }
    ctx.save();
    ctx.translate(w / 2, h * 0.35);
    ctx.scale(unit, unit);
    ctx.globalAlpha = enter;
    if (s.visual === "presenter") {
      const bob = 0.006 * Math.sin(time * 3);
      ctx.translate(0, bob);
      dot(0, 0.142, 0.164, accent, 0.077);
      dot(0, 0.063, 0.043, "#c88970", 0.054);
      dot(0, -0.055, 0.127, "#151e33", 0.145);
      for (const side of [-1, 1])
        dot(side * 0.108, -0.018, 0.02, "#e9a98a", 0.031);
      dot(0, -0.035, 0.111, "#ffcdac", 0.127);
      dot(-0.019, -0.143, 0.106, "#151e33", 0.045);
      const blink = Math.max(
        0.001,
        0.012 * Math.min(1, Math.abs((time % 3) - 1.7) * 14),
      );
      for (const side of [-1, 1]) {
        dot(side * 0.044, -0.04, 0.009, "#111931", blink);
        dot(side * 0.064, -0.005, 0.016, "#f3a291", 0.008);
      }
      dot(0, 0.029, 0.024, "#883e46", 0.003 + 0.019 * levels[i]);
      if (levels[i] > 0.35) dot(0, 0.034, 0.014, "#f99091", 0.007 * levels[i]);
    } else if (s.visual === "chart") {
      for (let k = 0; k < 6; k++) {
        const height =
          (0.06 + 0.043 * k) *
          (1 - Math.pow(1 - Math.max(0, Math.min(1, t * 2.3 - k * 0.14)), 3));
        ctx.fillStyle = k === 5 ? accent : "#92b9ed";
        ctx.beginPath();
        ctx.roundRect(-0.26 + k * 0.09, 0.15 - height, 0.069, height, 0.012);
        ctx.fill();
      }
    } else {
      for (let k = 0; k < 4; k++) {
        ctx.save();
        ctx.rotate(time * 0.24 + k * 0.77);
        ctx.beginPath();
        ctx.ellipse(0, 0, 0.248, 0.088, 0, 0, tau);
        ctx.strokeStyle = accent + "87";
        ctx.lineWidth = 0.002;
        ctx.stroke();
        dot(
          0.248 * Math.cos(time * 1.5 + k),
          0.088 * Math.sin(time * 1.5 + k),
          0.014,
          accent,
        );
        ctx.restore();
      }
      dot(0, 0, 0.055 + 0.004 * Math.sin(time * 4), accent);
    }
    ctx.restore();
    ctx.save();
    ctx.translate(w / 2, 0);
    label(
      String(index + 1).padStart(2, "0") +
        "   /   " +
        String(shots.length).padStart(2, "0"),
      h * 0.087,
      unit * 0.023,
      accent,
    );
    label(s.title, h * (0.69 + 0.025 * (1 - enter)), unit * 0.063, "#f8fafc");
    const lines = Array.from(s.line),
      n = Math.max(15, Math.floor((w * 0.83) / (unit * 0.034)));
    const groups = Math.ceil(lines.length / n);
    const offset = Math.floor(t * Math.ceil(groups / 2)) * 2 * n;
    for (let j = 0; j < 2; j++)
      label(
        lines.slice(offset + j * n, offset + (j + 1) * n).join(""),
        h * (0.79 + j * 0.057),
        unit * 0.032,
        "#e2e8f0",
      );
    ctx.restore();
    ctx.fillStyle = accent;
    ctx.fillRect(0, h - 5, (w * (i + 1)) / frames, 5);
    return canvas.toDataURL("image/jpeg", 0.9).split(",")[1];
  };
};
