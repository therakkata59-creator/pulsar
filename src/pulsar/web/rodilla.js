// Escrito por Matías Hernán
// La rodilla dibujada: de frente y por atrás, para tocar dónde duele, y de lado, para ver hasta dónde doblarla. Qué cambia en cada punto lo dice rodilla.py;
// aquí solo se dibuja y se toca. Lo usa la hoja de «Tengo una molestia» (molestia.js), en el gimnasio y al correr.
(() => {
  "use strict";
  const W = 200, H = 250, GAP = 16;  // cada vista; la de atrás va a la derecha
  // La rodilla derecha vista de frente: por fuera queda a la izquierda del dibujo. La izquierda es la misma, al revés.
  const SPOTS = {arriba: [0, 100, 71], rotula: [0, 100, 114], abajo: [0, 100, 158], afuera: [0, 47, 121], adentro: [0, 153, 121], atras: [1, 100, 118]};
  const FRONT = `
    <path class="kn-skin" d="M27 0C28 34 36 66 45 92C49 105 48 118 46 131C44 146 42 160 43 178C45 204 53 228 57 250H143C148 228 156 204 157 180C158 160 156 146 154 131C152 118 151 105 155 92C164 66 172 34 173 0Z"/>
    <path class="kn-muscle" d="M36 0C37 30 44 60 56 88C62 97 71 98 77 91C71 62 70 30 72 0Z"/>
    <path class="kn-muscle" d="M76 0C74 28 76 50 86 66C91 72 109 72 114 66C124 50 126 28 124 0Z"/>
    <path class="kn-muscle" d="M128 0C130 28 130 56 123 86C126 104 142 106 149 92C158 66 163 32 164 0Z"/>
    <path class="kn-muscle" d="M52 176C55 204 62 228 67 250H88C82 224 77 198 76 172C68 164 55 164 52 176Z"/>
    <path class="kn-muscle" d="M149 172C152 200 144 228 136 250H120C126 224 131 198 131 172C136 160 147 162 149 172Z"/>
    <path class="kn-fiber" d="M45 8C48 34 54 58 63 82M58 6C58 32 62 58 70 82M88 6C86 26 87 44 92 58M100 4V60M112 6C114 26 113 44 108 58M142 6C142 34 139 60 133 88M154 8C152 36 146 62 141 92M60 176C62 204 70 228 76 246M69 178C70 204 76 226 81 246M141 176C142 200 136 224 130 246"/>
    <path class="kn-bone" d="M84 164C82 194 88 224 93 250H114C119 224 123 194 120 164C110 172 94 172 84 164Z"/>
    <path class="kn-band" data-part="afuera" d="M31 6C36 52 41 92 45 122C48 142 55 156 70 166L77 158C64 148 58 136 56 118C53 86 46 46 40 6Z"/>
    <path class="kn-band" data-part="adentro" d="M144 98C148 118 146 142 132 170L123 165C134 142 136 120 134 100Z"/>
    <path class="kn-tendon" data-part="arriba" d="M84 62C90 70 110 70 116 62L114 92C107 87 93 87 86 92Z"/>
    <path class="kn-cap" data-part="rotula" d="M100 86C115 86 124 97 123 112C122 127 110 138 100 141C90 138 78 127 77 112C76 97 85 86 100 86Z"/>
    <path class="kn-tendon" data-part="abajo" d="M87 135C95 142 105 142 113 135L109 172C105 178 95 178 91 172Z"/>`;
  const BACK = `
    <path class="kn-skin" d="M27 0C28 34 36 66 45 92C49 105 48 118 46 131C40 150 36 166 38 186C41 212 52 232 58 250H142C148 232 159 212 162 186C164 166 160 150 154 131C152 118 151 105 155 92C164 66 172 34 173 0Z"/>
    <path class="kn-muscle" d="M38 0C40 36 46 66 53 94C55 108 55 118 57 128L68 122C72 100 86 78 95 58C99 40 98 18 96 0Z"/>
    <path class="kn-muscle" d="M104 0C102 18 101 40 105 58C114 78 128 100 132 122L143 130C145 118 145 108 147 94C154 66 160 36 162 0Z"/>
    <path class="kn-muscle" d="M70 126C56 146 46 166 48 188C52 212 66 230 82 234C94 226 97 200 97 172C96 152 88 136 70 126Z"/>
    <path class="kn-muscle" d="M130 126C144 146 154 166 152 188C148 212 134 230 118 234C106 226 103 200 103 172C104 152 112 136 130 126Z"/>
    <path class="kn-fiber" d="M52 8C54 38 58 66 62 104M68 6C70 34 72 58 70 92M84 6C84 26 82 44 80 62M148 8C146 38 142 66 138 104M132 6C130 34 128 58 130 92M116 6C116 26 118 44 120 62M68 140C58 160 56 184 66 212M80 148C76 170 78 196 84 220M132 140C142 160 144 184 134 212M120 148C124 170 122 196 116 220"/>
    <path class="kn-tendon" d="M88 238C96 232 104 232 112 238L108 250H92Z"/>
    <path class="kn-hollow" data-part="atras" d="M100 68C112 88 124 104 127 120C117 130 106 142 100 158C94 142 83 130 73 120C76 104 88 88 100 68Z"/>`;

  // Arriba y abajo la pierna sigue: se desvanece
  const FADE = `<defs><linearGradient id="kn-up" x1="0" y1="0" x2="0" y2="1"><stop class="kn-fade" offset=".1"/><stop class="kn-fade" offset="1" stop-opacity="0"/></linearGradient><linearGradient id="kn-low" x1="0" y1="1" x2="0" y2="0"><stop class="kn-fade" offset=".1"/><stop class="kn-fade" offset="1" stop-opacity="0"/></linearGradient></defs>
    <rect x="-2" y="-1" width="${W * 2 + GAP + 4}" height="34" fill="url(#kn-up)"/><rect x="-2" y="${H - 33}" width="${W * 2 + GAP + 4}" height="34" fill="url(#kn-low)"/>`;

  const flip = side => side === "izquierda";
  const place = ([view, x, y], side) => [view * (W + GAP) + (flip(side) && !view ? W - x : x), y];
  const art = (inside, x, turned) => `<g transform="translate(${turned ? x + W : x} 0)${turned ? " scale(-1 1)" : ""}">${inside}</g>`;

  // side: qué rodilla es; on: los puntos elegidos; small: sin nada que tocar
  function markup(side, on = [], small = false) {
    const left = flip(side), x = W + GAP, out = left ? [W, "end", 0, "start"] : [0, "start", W, "end"];
    const word = (at, y, text, anchor = "middle") => `<text x="${at}" y="${y}" text-anchor="${anchor}">${text}</text>`;
    const dots = Object.entries(SPOTS).map(([k, at]) => {
      const [cx, cy] = place(at, side), chosen = on.includes(k);
      return `<circle class="kn-dot${chosen ? " is-on" : ""}" cx="${cx}" cy="${cy}" r="${chosen ? 13 : 7}"/>${chosen ? `<circle class="kn-in" cx="${cx}" cy="${cy}" r="4.5"/>` : ""}`;
    }).join("");
    const lit = html => on.reduce((s, k) => s.replace(`data-part="${k}"`, `data-part="${k}" data-on="1"`), html);
    return `<svg viewBox="0 0 ${W * 2 + GAP} ${H + (small ? 0 : 22)}" aria-hidden="true">${art(lit(FRONT), 0, left)}${art(lit(BACK), x, !left)}${FADE}${dots}${small ? "" :
      word(out[0], 196, "fuera", out[1]) + word(out[2], 196, "dentro", out[3]) + word(W / 2, H + 16, "De frente") + word(x + W / 2, H + 16, "Por atrás")}</svg>`;
  }

  // El dibujo que se toca. names: qué se lee en cada punto; tap(punto): se eligió o se soltó
  function draw(names, side, on, tap) {
    const {el} = window.PulsarEntreno.kit, box = el("div", {class: "kn"});
    const wide = W * 2 + GAP, tall = H + 22;
    box.innerHTML = markup(side, on);
    box.append(...Object.entries(SPOTS).map(([k, at]) => {
      const [x, y] = place(at, side);
      return el("button", {type: "button", "aria-label": names[k], "aria-pressed": String(on.includes(k)), style: `left:${x / wide * 100}%;top:${y / tall * 100}%`, onclick: () => tap(k)});
    }));
    return box;
  }

  // De lado: la canilla quieta y el muslo hasta donde se dobla hoy. 0: como siempre.
  function bend(degrees) {
    const to = degrees || 120, at = d => { const r = (d - 90) * Math.PI / 180; return [52 + 40 * Math.cos(r), 58 + 40 * Math.sin(r)]; };  // 0°: el muslo derecho hacia arriba
    const point = (d, far = 1) => at(d).map((v, i) => [52, 58][i] + (v - [52, 58][i]) * far).map(v => v.toFixed(1)).join(" ");
    const arc = (a, b, css) => `<path class="${css}" d="M${point(a, .62)}A24.8 24.8 0 0 1 ${point(b, .62)}"/>`;
    return `<svg class="kn-bend" viewBox="28 8 76 102" aria-hidden="true"><path class="kn-leg is-past" d="M52 58L${point(0)}"/>${degrees ? arc(degrees, 130, "kn-no") : ""}${arc(0, to, "kn-yes")}` +
      `<path class="kn-leg" d="M52 104V58"/><path class="kn-leg is-up" d="M52 58L${point(to)}"/><circle class="kn-cap" cx="52" cy="58" r="6"/></svg>`;
  }

  window.PulsarRodilla = {markup, draw, bend, SPOTS};
})();
