// A layered, animated ribbon sphere. All artwork is drawn locally.
(() => {
  const canvas = document.querySelector("canvas");
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const motion = document.querySelector("#motion");
  motion.checked = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const tau = Math.PI * 2,
    r = 220;
  ctx.translate(310, 310);
  const wash = (x, y, radius, colors) => {
    const g = ctx.createRadialGradient(x, y, 0, x, y, radius);
    colors.forEach((color, i) =>
      g.addColorStop(i / (colors.length - 1), color),
    );
    ctx.fillStyle = g;
    ctx.fillRect(-300, -300, 600, 600);
  };
  let last = -1000;
  function draw(ms) {
    const active = document.body.classList.contains("talking");
    if (!motion.checked) requestAnimationFrame(draw);
    if (ms && ms - last < (active ? 42 : 83)) return;
    last = ms;
    const t = ms * 0.00068;
    ctx.clearRect(-310, -310, 620, 620);
    ctx.save();
    if (active) {
      const zoom = 1.04 + 0.045 * Math.sin(t * 8);
      ctx.scale(zoom, zoom);
    }
    wash(0, 0, 293, ["#7689ff", "#7389ff78", "#84a7ff00"]);
    ctx.beginPath();
    ctx.arc(0, 0, r, 0, tau);
    ctx.clip();
    wash(26, 40, 307, ["#1725a9", "#4843ef", "#a97fff", "#e8e6ff"]);
    wash(-132, -118, 315, ["#f6ffff", "#66edff", "#5fbaff00"]);
    wash(141, -73, 244, ["#ffcbff", "#a365f9a0", "#9964ff00"]);
    wash(38, 185, 224, ["#7856ec", "#6423e08f", "#4936c800"]);
    ctx.globalCompositeOperation = "screen";
    for (let layer = 0; layer < 4; layer++) {
      ctx.save();
      ctx.rotate(
        [-0.42, 0.33, -0.26, -0.8][layer] + 0.08 * Math.sin(t + layer),
      );
      const color = [
        "114,247,255",
        "252,167,255",
        "181,223,255",
        "117,161,255",
      ][layer];
      for (let j = -24; j <= 24; j++) {
        const v = j / 24;
        ctx.beginPath();
        for (let x = -222; x <= 222; x += 4) {
          const u = x / r,
            h = Math.sqrt(Math.max(0, 1 - u * u));
          const y =
            h *
            (62 * Math.sin(3.9 * u + layer * 1.95 + t * 0.79 + 0.93 * v) +
              48 * Math.sin(2.6 * u - layer + t * 0.6 + v * 0.4) +
              v * 88 +
              [18, -42, 30, -4][layer] +
              (active ? 12 * Math.sin(u * 11 + t * 7) : 0));
          ctx.lineTo(x, y);
        }
        ctx.strokeStyle =
          "rgba(" + color + "," + (0.08 + 0.37 * (1 - Math.abs(v))) + ")";
        ctx.lineWidth = j % 5 === 0 ? 1.45 : 0.7;
        ctx.stroke();
      }
      ctx.restore();
    }
    wash(-64, -165, 145, ["#ffffff8c", "#ffffff00"]);
    wash(0, 0, r, [
      "#ffffff00",
      "#ffffff00",
      "#ffffff00",
      "#ffffff05",
      "#d8fdff8a",
    ]);
    for (let i = 0; i < 640; i++) {
      const a = i * 2.4 + t * 0.07,
        rad = Math.sqrt(i / 640) * 217;
      ctx.fillStyle =
        "rgba(255,255,255," + (0.35 + 0.29 * Math.sin(5 * i + t)) + ")";
      ctx.fillRect(rad * Math.cos(a), rad * Math.sin(a), 1.7, 1.7);
    }
    ctx.restore();
  }
  motion.addEventListener("change", () => {
    document.body.classList.toggle("still", motion.checked);
    if (!motion.checked) requestAnimationFrame(draw);
  });
  draw(0);
})();
