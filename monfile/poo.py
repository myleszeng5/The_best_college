from flask import Flask, render_template_string

app = Flask(__name__)

HTML_JEU = r"""
<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, user-scalable=no">
<title>Stickman Rush</title>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; overflow: hidden; background: #080d20; font-family: Arial, sans-serif; color: white; }
  canvas { display: block; width: 100vw; height: 100vh; }
  #hud { position: fixed; top: 18px; left: 18px; z-index: 2; font-size: 20px; font-weight: bold; text-shadow: 0 2px 8px #000; }
  #help { position: fixed; bottom: 18px; left: 50%; transform: translateX(-50%); color: #dce8ff; opacity: .8; text-align: center; }
  #screen { position: fixed; inset: 0; z-index: 3; display: flex; flex-direction: column; justify-content: center; align-items: center; background: #080d20cc; text-align: center; }
  #screen h1 { margin: 0 0 10px; font-size: clamp(36px, 8vw, 72px); color: #62e8ff; text-shadow: 0 0 24px #00bfff; }
  #screen p { padding: 0 20px; max-width: 500px; line-height: 1.6; }
  button { border: 0; border-radius: 12px; padding: 14px 28px; color: #07101f; background: #62e8ff; font-weight: bold; font-size: 20px; cursor: pointer; box-shadow: 0 0 24px #00bfff88; }
  @media (pointer: coarse) { #help { bottom: 70px; } }
</style>
</head>
<body>
<canvas id="game"></canvas>
<div id="hud">⭐ <span id="score">0</span></div>
<div id="help">Espace / ↑ / clic / toucher pour sauter</div>
<div id="screen">
  <h1 id="title">STICKMAN RUSH</h1>
  <p id="message">Saute par-dessus les obstacles et récupère les étoiles. Plus tu avances, plus ça accélère !</p>
  <button id="start">Jouer</button>
</div>

<script>
const canvas = document.getElementById("game");
const ctx = canvas.getContext("2d");
const screen = document.getElementById("screen");
const scoreText = document.getElementById("score");

let W, H, ground, running = false, lastTime = 0;
let distance = 0, stars = 0, speed = 330, spawnTimer = 0, shake = 0;
let obstacles = [], pickups = [], particles = [];
const player = { x: 130, y: 0, vy: 0, jumping: false };
const gravity = 1900;

function resize() {
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  W = innerWidth; H = innerHeight; ground = H - 90;
  canvas.width = W * dpr; canvas.height = H * dpr;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  if (!player.jumping) player.y = ground;
}
window.addEventListener("resize", resize);
resize();

function jump() {
  if (!running) return;
  if (!player.jumping) {
    player.vy = -690;
    player.jumping = true;
    burst(player.x, player.y, "#62e8ff", 10);
  }
}
document.addEventListener("keydown", e => {
  if (["Space", "ArrowUp", "KeyW"].includes(e.code)) {
    e.preventDefault();
    jump();
  }
});
canvas.addEventListener("pointerdown", jump);

document.getElementById("start").addEventListener("click", () => {
  distance = 0; stars = 0; speed = 330; spawnTimer = 0;
  obstacles = []; pickups = []; particles = [];
  player.y = ground; player.vy = 0; player.jumping = false;
  scoreText.textContent = "0";
  screen.style.display = "none";
  running = true;
  lastTime = performance.now();
  requestAnimationFrame(loop);
});

function burst(x, y, color, count) {
  for (let i = 0; i < count; i++) {
    const a = Math.random() * Math.PI * 2;
    const v = 50 + Math.random() * 230;
    particles.push({ x, y, vx: Math.cos(a) * v, vy: Math.sin(a) * v,
      life: .35 + Math.random() * .5, max: .85, color, size: 2 + Math.random() * 4 });
  }
}

function endGame() {
  running = false;
  screen.style.display = "flex";
  document.getElementById("title").textContent = "PARTIE TERMINÉE";
  document.getElementById("message").textContent =
    `Distance : ${Math.floor(distance)} m — Étoiles : ${stars}. Prêt pour une nouvelle course ?`;
  document.getElementById("start").textContent = "Rejouer";
}

function loop(now) {
  if (!running) return;
  const dt = Math.min((now - lastTime) / 1000, .04);
  lastTime = now;
  update(dt);
  draw(now / 1000);
  requestAnimationFrame(loop);
}

function update(dt) {
  distance += speed * dt / 10;
  speed = Math.min(700, 330 + distance * 1.4);
  spawnTimer -= dt;

  if (spawnTimer <= 0) {
    const h = 35 + Math.random() * 40;
    obstacles.push({ x: W + 30, w: 25 + Math.random() * 22, h });
    if (Math.random() < .8) pickups.push({ x: W + 170, y: ground - 100 - Math.random() * 70, r: 12, spin: 0 });
    spawnTimer = Math.max(.85, 1.65 - distance / 700) + Math.random() * .45;
  }

  player.vy += gravity * dt;
  player.y += player.vy * dt;
  if (player.y >= ground) {
    player.y = ground; player.vy = 0; player.jumping = false;
  }

  for (const o of obstacles) {
    o.x -= speed * dt;
    const playerBottom = player.y;
    if (o.x < player.x + 20 && o.x + o.w > player.x - 15 &&
        playerBottom > ground - o.h + 8) {
      shake = 12;
      burst(player.x, player.y - 35, "#ff6688", 22);
      endGame();
      return;
    }
  }
  obstacles = obstacles.filter(o => o.x + o.w > -20);

  for (const p of pickups) {
    p.x -= speed * dt;
    p.spin += dt * 5;
    if (Math.hypot(p.x - player.x, p.y - (player.y - 45)) < 36) {
      p.taken = true; stars++;
      scoreText.textContent = String(stars);
      burst(p.x, p.y, "#ffe66d", 14);
    }
  }
  pickups = pickups.filter(p => p.x > -30 && !p.taken);

  for (const p of particles) {
    p.x += p.vx * dt; p.y += p.vy * dt;
    p.vy += 400 * dt; p.life -= dt;
  }
  particles = particles.filter(p => p.life > 0);
  shake = Math.max(0, shake - 35 * dt);
}

function drawStickman(t) {
  const x = player.x, y = player.y;
  const run = player.jumping ? 0 : Math.sin(t * 13);
  ctx.save();
  ctx.lineCap = "round";
  ctx.lineWidth = 6;
  ctx.shadowBlur = 18;
  ctx.shadowColor = "#62e8ff";
  ctx.strokeStyle = "#e8f7ff";
  ctx.fillStyle = "#e8f7ff";

  // Tête et corps
  ctx.beginPath(); ctx.arc(x, y - 70, 13, 0, Math.PI * 2); ctx.fill();
  ctx.beginPath(); ctx.moveTo(x, y - 57); ctx.lineTo(x, y - 28); ctx.stroke();

  // Bras animés
  ctx.beginPath();
  ctx.moveTo(x, y - 50); ctx.lineTo(x - 19, y - 39 + run * 7);
  ctx.moveTo(x, y - 50); ctx.lineTo(x + 19, y - 39 - run * 7);
  ctx.stroke();

  // Jambes
  ctx.beginPath();
  ctx.moveTo(x, y - 28); ctx.lineTo(x - 15 - run * 10, y - 2);
  ctx.moveTo(x, y - 28); ctx.lineTo(x + 15 + run * 10, y - 2);
  ctx.stroke();
  ctx.restore();
}

function draw(t) {
  ctx.save();
  if (shake) ctx.translate((Math.random() - .5) * shake, (Math.random() - .5) * shake);

  const sky = ctx.createLinearGradient(0, 0, 0, H);
  sky.addColorStop(0, "#101b43"); sky.addColorStop(1, "#37245a");
  ctx.fillStyle = sky; ctx.fillRect(0, 0, W, H);

  // Lueur et étoiles du ciel
  ctx.fillStyle = "#fff";
  for (let i = 0; i < 45; i++) {
    const x = (i * 173 + t * 8) % W, y = (i * 79) % Math.max(1, ground - 120);
    ctx.globalAlpha = .35 + .5 * Math.abs(Math.sin(t + i));
    ctx.fillRect(x, y, 2, 2);
  }
  ctx.globalAlpha = 1;

  // Silhouette de ville en arrière-plan
  ctx.fillStyle = "#171b3e";
  for (let i = 0; i < W / 55 + 2; i++) {
    const x = i * 55 - (distance * 8 % 55);
    const h = 45 + (i * 37 % 100);
    ctx.fillRect(x, ground - h, 42, h);
    ctx.fillStyle = "#39406c";
    ctx.fillRect(x + 9, ground - h + 14, 4, 5);
    ctx.fillRect(x + 25, ground - h + 30, 4, 5);
    ctx.fillStyle = "#171b3e";
  }

  // Sol
  ctx.fillStyle = "#10152d"; ctx.fillRect(0, ground, W, H - ground);
  ctx.fillStyle = "#62e8ff"; ctx.shadowColor = "#62e8ff"; ctx.shadowBlur = 15;
  ctx.fillRect(0, ground, W, 3); ctx.shadowBlur = 0;

  // Lignes de vitesse
  ctx.strokeStyle = "#92a9ff33"; ctx.lineWidth = 2;
  for (let i = 0; i < 12; i++) {
    const x = (i * 130 - distance * 22 % 130);
    ctx.beginPath(); ctx.moveTo(x, ground + 22 + i % 3 * 15); ctx.lineTo(x + 45, ground + 22 + i % 3 * 15); ctx.stroke();
  }

  // Obstacles
  for (const o of obstacles) {
    ctx.fillStyle = "#ff5577"; ctx.shadowColor = "#ff5577"; ctx.shadowBlur = 18;
    ctx.beginPath(); ctx.roundRect(o.x, ground - o.h, o.w, o.h, 7); ctx.fill();
    ctx.shadowBlur = 0;
  }

  // Étoiles
  for (const p of pickups) {
    ctx.save(); ctx.translate(p.x, p.y); ctx.rotate(p.spin);
    ctx.fillStyle = "#ffe66d"; ctx.shadowColor = "#ffe66d"; ctx.shadowBlur = 20;
    ctx.beginPath();
    for (let i = 0; i < 10; i++) {
      const a = i * Math.PI / 5 - Math.PI / 2;
      const r = i % 2 ? 5 : 12;
      ctx.lineTo(Math.cos(a) * r, Math.sin(a) * r);
    }
    ctx.closePath(); ctx.fill(); ctx.restore();
  }

  drawStickman(t);

  for (const p of particles) {
    ctx.globalAlpha = Math.max(0, p.life / p.max);
    ctx.fillStyle = p.color; ctx.shadowColor = p.color; ctx.shadowBlur = 12;
    ctx.beginPath(); ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2); ctx.fill();
  }
  ctx.globalAlpha = 1; ctx.shadowBlur = 0;
  ctx.restore();
}
</script>
</body>
</html>
"""

@app.route("/")
def accueil():
    return render_template_string(HTML_JEU)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5001, debug=False)
