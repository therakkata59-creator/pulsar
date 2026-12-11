// Escrito por Matías Hernán
// «Caja sellada» de libsodium (crypto_box_seal): el formato que exige GitHub para guardar un secreto de
// Actions desde el navegador. Con ella la página deja la llave privada de Pulsar en los secretos de TU
// repositorio sin que pase por ningún otro lado.
//
//   salida = llave efímera (32) ‖ etiqueta Poly1305 (16) ‖ mensaje cifrado con XSalsa20
//   nonce  = BLAKE2b de 24 bytes de (llave efímera ‖ llave de GitHub)
//   llave  = HSalsa20(X25519(efímera privada, llave de GitHub), 0)
//
// Todo en JavaScript simple (sin librerías): X25519 (RFC 7748), Salsa20/HSalsa20, Poly1305 y BLAKE2b.
// Las pruebas lo comparan con las implementaciones de Python y con los vectores publicados de NaCl.
"use strict";
(function (global) {
  // ------------------------------------------------------------ utilidades
  function concat(...parts) {
    const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
    let at = 0;
    for (const p of parts) { out.set(p, at); at += p.length; }
    return out;
  }
  function toBig(bytes) {  // little-endian
    let x = 0n;
    for (let i = bytes.length - 1; i >= 0; i--) x = (x << 8n) | BigInt(bytes[i]);
    return x;
  }
  function fromBig(x, length) {
    const out = new Uint8Array(length);
    for (let i = 0; i < length; i++) { out[i] = Number(x & 255n); x >>= 8n; }
    return out;
  }
  function randomBytes(length) {
    const out = new Uint8Array(length);
    const source = global.crypto && global.crypto.getRandomValues ? global.crypto : null;
    if (!source) throw new Error("Este navegador no tiene números aleatorios seguros.");
    source.getRandomValues(out);
    return out;
  }

  // ------------------------------------------------------- X25519 (RFC 7748)
  const P = (1n << 255n) - 19n;
  const A24 = 121665n;
  const mod = a => { const r = a % P; return r >= 0n ? r : r + P; };
  function power(base, exp) {
    let result = 1n;
    base = mod(base);
    while (exp > 0n) {
      if (exp & 1n) result = result * base % P;
      base = base * base % P;
      exp >>= 1n;
    }
    return result;
  }
  function x25519(scalar, point) {
    const k = Uint8Array.from(scalar);
    k[0] &= 248; k[31] &= 127; k[31] |= 64;
    const n = toBig(k);
    const u = Uint8Array.from(point);
    u[31] &= 127;
    const x1 = mod(toBig(u));
    let x2 = 1n, z2 = 0n, x3 = x1, z3 = 1n, swap = 0n;
    for (let t = 254n; t >= 0n; t--) {
      const bit = (n >> t) & 1n;
      swap ^= bit;
      if (swap) { [x2, x3] = [x3, x2]; [z2, z3] = [z3, z2]; }
      swap = bit;
      const a = mod(x2 + z2), aa = a * a % P, b = mod(x2 - z2), bb = b * b % P, e = mod(aa - bb);
      const c = mod(x3 + z3), d = mod(x3 - z3), da = d * a % P, cb = c * b % P;
      x3 = mod((da + cb) * (da + cb));
      z3 = mod(x1 * mod((da - cb) * (da - cb)));
      x2 = aa * bb % P;
      z2 = mod(e * mod(aa + A24 * e));
    }
    if (swap) { [x2, x3] = [x3, x2]; [z2, z3] = [z3, z2]; }
    return fromBig(mod(x2 * power(z2, P - 2n)), 32);
  }
  const BASE_POINT = Uint8Array.from({length: 32}, (_, i) => (i === 0 ? 9 : 0));

  // ------------------------------------------------------- Salsa20 y HSalsa20
  const SIGMA = new TextEncoder().encode("expand 32-byte k");
  const word = (b, o) => (b[o] | (b[o + 1] << 8) | (b[o + 2] << 16) | (b[o + 3] << 24)) >>> 0;
  const rotl = (v, c) => (v << c) | (v >>> (32 - c));

  // input: 16 bytes (nonce y contador, o el nonce de HSalsa20); key: 32 bytes.
  function salsaCore(input, key, hsalsa) {
    const j = new Uint32Array(16);
    j[0] = word(SIGMA, 0); j[5] = word(SIGMA, 4); j[10] = word(SIGMA, 8); j[15] = word(SIGMA, 12);
    for (let i = 0; i < 4; i++) {
      j[1 + i] = word(key, 4 * i);
      j[11 + i] = word(key, 16 + 4 * i);
      j[6 + i] = word(input, 4 * i);
    }
    const x = Uint32Array.from(j);
    for (let round = 0; round < 20; round += 2) {
      x[4] ^= rotl((x[0] + x[12]) | 0, 7); x[8] ^= rotl((x[4] + x[0]) | 0, 9);
      x[12] ^= rotl((x[8] + x[4]) | 0, 13); x[0] ^= rotl((x[12] + x[8]) | 0, 18);
      x[9] ^= rotl((x[5] + x[1]) | 0, 7); x[13] ^= rotl((x[9] + x[5]) | 0, 9);
      x[1] ^= rotl((x[13] + x[9]) | 0, 13); x[5] ^= rotl((x[1] + x[13]) | 0, 18);
      x[14] ^= rotl((x[10] + x[6]) | 0, 7); x[2] ^= rotl((x[14] + x[10]) | 0, 9);
      x[6] ^= rotl((x[2] + x[14]) | 0, 13); x[10] ^= rotl((x[6] + x[2]) | 0, 18);
      x[3] ^= rotl((x[15] + x[11]) | 0, 7); x[7] ^= rotl((x[3] + x[15]) | 0, 9);
      x[11] ^= rotl((x[7] + x[3]) | 0, 13); x[15] ^= rotl((x[11] + x[7]) | 0, 18);

      x[1] ^= rotl((x[0] + x[3]) | 0, 7); x[2] ^= rotl((x[1] + x[0]) | 0, 9);
      x[3] ^= rotl((x[2] + x[1]) | 0, 13); x[0] ^= rotl((x[3] + x[2]) | 0, 18);
      x[6] ^= rotl((x[5] + x[4]) | 0, 7); x[7] ^= rotl((x[6] + x[5]) | 0, 9);
      x[4] ^= rotl((x[7] + x[6]) | 0, 13); x[5] ^= rotl((x[4] + x[7]) | 0, 18);
      x[11] ^= rotl((x[10] + x[9]) | 0, 7); x[8] ^= rotl((x[11] + x[10]) | 0, 9);
      x[9] ^= rotl((x[8] + x[11]) | 0, 13); x[10] ^= rotl((x[9] + x[8]) | 0, 18);
      x[12] ^= rotl((x[15] + x[14]) | 0, 7); x[13] ^= rotl((x[12] + x[15]) | 0, 9);
      x[14] ^= rotl((x[13] + x[12]) | 0, 13); x[15] ^= rotl((x[14] + x[13]) | 0, 18);
    }
    const words = hsalsa ? [x[0], x[5], x[10], x[15], x[6], x[7], x[8], x[9]]
      : Array.from(x, (v, i) => (v + j[i]) >>> 0);
    const out = new Uint8Array(words.length * 4);
    words.forEach((v, i) => { out[4 * i] = v & 255; out[4 * i + 1] = (v >>> 8) & 255; out[4 * i + 2] = (v >>> 16) & 255; out[4 * i + 3] = v >>> 24; });
    return out;
  }
  const hsalsa20 = (key, input16) => salsaCore(input16, key, true);

  // Flujo de XSalsa20: la llave se deriva con los primeros 16 bytes del nonce; los 8 restantes van a Salsa20.
  function xsalsa20(key, nonce24, length) {
    const sub = hsalsa20(key, nonce24.subarray(0, 16));
    const block = new Uint8Array(16);
    block.set(nonce24.subarray(16, 24), 0);
    const out = new Uint8Array(length);
    for (let at = 0, counter = 0; at < length; at += 64, counter++) {
      let c = counter;
      for (let i = 8; i < 16; i++) { block[i] = c & 255; c = Math.floor(c / 256); }
      const chunk = salsaCore(block, sub, false);
      out.set(chunk.subarray(0, Math.min(64, length - at)), at);
    }
    return out;
  }

  // ------------------------------------------------------------------ Poly1305
  const P1305 = (1n << 130n) - 5n;
  const CLAMP = 0x0ffffffc0ffffffc0ffffffc0fffffffn;
  function poly1305(message, key) {
    const r = toBig(key.subarray(0, 16)) & CLAMP;
    const s = toBig(key.subarray(16, 32));
    let acc = 0n;
    for (let i = 0; i < message.length; i += 16) {
      const chunk = message.subarray(i, i + 16);
      acc = (acc + toBig(chunk) + (1n << BigInt(8 * chunk.length))) * r % P1305;
    }
    return fromBig((acc + s) & ((1n << 128n) - 1n), 16);
  }

  // ------------------------------------------------------------------- BLAKE2b
  const IV = [0x6a09e667f3bcc908n, 0xbb67ae8584caa73bn, 0x3c6ef372fe94f82bn, 0xa54ff53a5f1d36f1n,
    0x510e527fade682d1n, 0x9b05688c2b3e6c1fn, 0x1f83d9abfb41bd6bn, 0x5be0cd19137e2179n];
  const ORDER = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15], [14, 10, 4, 8, 9, 15, 13, 6, 1, 12, 0, 2, 11, 7, 5, 3],
    [11, 8, 12, 0, 5, 2, 15, 13, 10, 14, 3, 6, 7, 1, 9, 4], [7, 9, 3, 1, 13, 12, 11, 14, 2, 6, 5, 10, 4, 0, 15, 8],
    [9, 0, 5, 7, 2, 4, 10, 15, 14, 1, 11, 12, 6, 8, 3, 13], [2, 12, 6, 10, 0, 11, 8, 3, 4, 13, 7, 5, 15, 14, 1, 9],
    [12, 5, 1, 15, 14, 13, 4, 10, 0, 7, 6, 3, 9, 2, 8, 11], [13, 11, 7, 14, 12, 1, 3, 9, 5, 0, 15, 4, 8, 6, 2, 10],
    [6, 15, 14, 9, 11, 3, 0, 8, 12, 2, 13, 7, 1, 4, 10, 5], [10, 2, 8, 4, 7, 6, 1, 5, 15, 11, 9, 14, 3, 12, 13, 0],
  ];
  const M64 = (1n << 64n) - 1n;
  const rotr64 = (x, n) => ((x >> n) | (x << (64n - n))) & M64;
  function blake2b(input, outLength) {
    const h = IV.slice();
    h[0] ^= 0x01010000n ^ BigInt(outLength);  // sin llave
    const blocks = Math.max(1, Math.ceil(input.length / 128));
    let counted = 0n;
    for (let b = 0; b < blocks; b++) {
      const part = input.subarray(b * 128, (b + 1) * 128);
      const chunk = new Uint8Array(128);
      chunk.set(part);
      counted += BigInt(part.length);
      const m = Array.from({length: 16}, (_, i) => toBig(chunk.subarray(8 * i, 8 * i + 8)));
      const v = h.concat(IV);
      v[12] ^= counted & M64;
      v[13] ^= counted >> 64n;
      if (b === blocks - 1) v[14] ^= M64;
      const g = (a, bb, c, d, x, y) => {
        v[a] = (v[a] + v[bb] + x) & M64; v[d] = rotr64(v[d] ^ v[a], 32n);
        v[c] = (v[c] + v[d]) & M64; v[bb] = rotr64(v[bb] ^ v[c], 24n);
        v[a] = (v[a] + v[bb] + y) & M64; v[d] = rotr64(v[d] ^ v[a], 16n);
        v[c] = (v[c] + v[d]) & M64; v[bb] = rotr64(v[bb] ^ v[c], 63n);
      };
      for (let round = 0; round < 12; round++) {
        const s = ORDER[round % 10];
        g(0, 4, 8, 12, m[s[0]], m[s[1]]); g(1, 5, 9, 13, m[s[2]], m[s[3]]);
        g(2, 6, 10, 14, m[s[4]], m[s[5]]); g(3, 7, 11, 15, m[s[6]], m[s[7]]);
        g(0, 5, 10, 15, m[s[8]], m[s[9]]); g(1, 6, 11, 12, m[s[10]], m[s[11]]);
        g(2, 7, 8, 13, m[s[12]], m[s[13]]); g(3, 4, 9, 14, m[s[14]], m[s[15]]);
      }
      for (let i = 0; i < 8; i++) h[i] ^= v[i] ^ v[i + 8];
    }
    return concat(...h.map(x => fromBig(x, 8))).slice(0, outLength);
  }

  // ------------------------------------------------------------- caja sellada
  // message y recipientKey: Uint8Array. ephemeralKey solo lo pasan las pruebas (para repetir el resultado).
  function seal(message, recipientKey, ephemeralKey) {
    if (!(recipientKey instanceof Uint8Array) || recipientKey.length !== 32) throw new Error("Llave de GitHub inválida.");
    const secret = ephemeralKey ? Uint8Array.from(ephemeralKey) : randomBytes(32);
    const ephemeral = x25519(secret, BASE_POINT);
    const nonce = blake2b(concat(ephemeral, recipientKey), 24);
    const shared = x25519(secret, recipientKey);
    secret.fill(0);
    if (shared.every(b => b === 0)) throw new Error("Llave de GitHub inválida.");
    const key = hsalsa20(shared, new Uint8Array(16));
    const stream = xsalsa20(key, nonce, 32 + message.length);
    const cipher = new Uint8Array(message.length);
    for (let i = 0; i < message.length; i++) cipher[i] = message[i] ^ stream[32 + i];
    const tag = poly1305(cipher, stream.subarray(0, 32));
    return concat(ephemeral, tag, cipher);
  }

  const api = {seal, x25519, hsalsa20, xsalsa20, poly1305, blake2b, BASE_POINT};
  global.PulsarSello = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
