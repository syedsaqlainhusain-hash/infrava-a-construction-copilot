"use client";

import * as React from "react";
import * as THREE from "three";

export type Vec3 = [number, number, number];
export type Strut = { a: Vec3; b: Vec3; t?: number };

const UP = new THREE.Vector3(0, 1, 0);

/**
 * Draws many steel members in a single draw call. Each strut is a unit box
 * stretched and rotated to span from `a` to `b` — enough to build lattice
 * masts, jibs, scaffolds and rebar cages out of plain line segments.
 */
export function Struts({
  struts,
  thickness = 0.06,
  color = "#8a97a6",
  roughness = 0.38,
  metalness = 0.92,
  emissive,
  emissiveIntensity = 0,
}: {
  struts: Strut[];
  thickness?: number;
  color?: string;
  roughness?: number;
  metalness?: number;
  emissive?: string;
  emissiveIntensity?: number;
}) {
  const ref = React.useRef<THREE.InstancedMesh>(null);

  React.useLayoutEffect(() => {
    const mesh = ref.current;
    if (!mesh) return;

    const m = new THREE.Matrix4();
    const q = new THREE.Quaternion();
    const dir = new THREE.Vector3();
    const mid = new THREE.Vector3();
    const a = new THREE.Vector3();
    const b = new THREE.Vector3();
    const scale = new THREE.Vector3();

    struts.forEach((s, i) => {
      a.set(...s.a);
      b.set(...s.b);
      dir.subVectors(b, a);
      const len = dir.length() || 0.0001;
      mid.addVectors(a, b).multiplyScalar(0.5);
      q.setFromUnitVectors(UP, dir.normalize());
      const t = s.t ?? thickness;
      scale.set(t, len, t);
      m.compose(mid, q, scale);
      mesh.setMatrixAt(i, m);
    });

    mesh.count = struts.length;
    mesh.instanceMatrix.needsUpdate = true;
    mesh.computeBoundingSphere();
  }, [struts, thickness]);

  return (
    <instancedMesh ref={ref} args={[undefined, undefined, Math.max(struts.length, 1)]} castShadow>
      <boxGeometry args={[1, 1, 1]} />
      <meshStandardMaterial
        color={color}
        roughness={roughness}
        metalness={metalness}
        emissive={emissive ?? "#000000"}
        emissiveIntensity={emissive ? emissiveIntensity : 0}
      />
    </instancedMesh>
  );
}

/** Square lattice tower: 4 legs, horizontal rings and alternating K-braces. */
export function latticeMast({
  width,
  height,
  segments,
  y0 = 0,
}: {
  width: number;
  height: number;
  segments: number;
  y0?: number;
}): Strut[] {
  const h = width / 2;
  const step = height / segments;
  const corners: Vec3[] = [
    [-h, 0, -h],
    [h, 0, -h],
    [h, 0, h],
    [-h, 0, h],
  ];
  const out: Strut[] = [];

  // legs
  for (const c of corners) {
    out.push({ a: [c[0], y0, c[2]], b: [c[0], y0 + height, c[2]], t: 0.085 });
  }

  for (let s = 0; s <= segments; s++) {
    const y = y0 + s * step;
    // horizontal ring
    for (let i = 0; i < 4; i++) {
      const p = corners[i];
      const n = corners[(i + 1) % 4];
      out.push({ a: [p[0], y, p[2]], b: [n[0], y, n[2]], t: 0.05 });
    }
    if (s === segments) break;
    // diagonals, direction flipped each segment for a woven look
    for (let i = 0; i < 4; i++) {
      const p = corners[i];
      const n = corners[(i + 1) % 4];
      const flip = (s + i) % 2 === 0;
      out.push(
        flip
          ? { a: [p[0], y, p[2]], b: [n[0], y + step, n[2]], t: 0.042 }
          : { a: [n[0], y, n[2]], b: [p[0], y + step, p[2]], t: 0.042 },
      );
    }
  }
  return out;
}

/** Horizontal triangular truss along +X, apex on top — a crane jib. */
export function trussJib({
  length,
  width,
  depth,
  bays,
  x0 = 0,
}: {
  length: number;
  width: number;
  depth: number;
  bays: number;
  x0?: number;
}): Strut[] {
  const step = length / bays;
  const w = width / 2;
  const out: Strut[] = [];

  const bottomL = (x: number): Vec3 => [x, 0, -w];
  const bottomR = (x: number): Vec3 => [x, 0, w];
  const top = (x: number): Vec3 => [x, depth, 0];

  // chords
  out.push({ a: bottomL(x0), b: bottomL(x0 + length), t: 0.055 });
  out.push({ a: bottomR(x0), b: bottomR(x0 + length), t: 0.055 });
  out.push({ a: top(x0), b: top(x0 + length), t: 0.05 });

  for (let i = 0; i <= bays; i++) {
    const x = x0 + i * step;
    out.push({ a: bottomL(x), b: bottomR(x), t: 0.034 });
    out.push({ a: bottomL(x), b: top(x), t: 0.034 });
    out.push({ a: bottomR(x), b: top(x), t: 0.034 });
    if (i === bays) break;
    const nx = x + step;
    out.push({ a: bottomL(x), b: bottomR(nx), t: 0.03 });
    out.push({ a: bottomR(x), b: top(nx), t: 0.03 });
  }
  return out;
}

/** Scaffolding frame: uprights, ledgers and diagonal bracing on one face. */
export function scaffold({
  width,
  height,
  depth,
  lifts,
  bays,
}: {
  width: number;
  height: number;
  depth: number;
  lifts: number;
  bays: number;
}): Strut[] {
  const out: Strut[] = [];
  const bayW = width / bays;
  const lift = height / lifts;

  for (let i = 0; i <= bays; i++) {
    const x = i * bayW;
    out.push({ a: [x, 0, 0], b: [x, height, 0], t: 0.045 });
    out.push({ a: [x, 0, depth], b: [x, height, depth], t: 0.045 });
  }
  for (let l = 0; l <= lifts; l++) {
    const y = l * lift;
    out.push({ a: [0, y, 0], b: [width, y, 0], t: 0.035 });
    out.push({ a: [0, y, depth], b: [width, y, depth], t: 0.035 });
    for (let i = 0; i <= bays; i++) {
      out.push({ a: [i * bayW, y, 0], b: [i * bayW, y, depth], t: 0.03 });
    }
    if (l === lifts) break;
    for (let i = 0; i < bays; i++) {
      const flip = (l + i) % 2 === 0;
      out.push(
        flip
          ? { a: [i * bayW, y, 0], b: [(i + 1) * bayW, y + lift, 0], t: 0.028 }
          : { a: [(i + 1) * bayW, y, 0], b: [i * bayW, y + lift, 0], t: 0.028 },
      );
    }
  }
  return out;
}

/** Rebar cage for a column or footing: longitudinal bars plus stirrups. */
export function rebarCage({
  width,
  height,
  bars = 4,
  stirrups = 7,
}: {
  width: number;
  height: number;
  bars?: number;
  stirrups?: number;
}): Strut[] {
  const out: Strut[] = [];
  const h = width / 2;
  const per = Math.max(1, Math.floor(bars / 4));
  const pts: Vec3[] = [];
  for (let i = 0; i < per; i++) {
    const o = per === 1 ? 0 : (i / (per - 1) - 0.5) * width * 0.6;
    pts.push([-h, 0, o], [h, 0, o], [o, 0, -h], [o, 0, h]);
  }
  for (const p of pts) out.push({ a: [p[0], 0, p[2]], b: [p[0], height, p[2]], t: 0.028 });

  const corners: Vec3[] = [
    [-h, 0, -h],
    [h, 0, -h],
    [h, 0, h],
    [-h, 0, h],
  ];
  for (let s = 0; s < stirrups; s++) {
    const y = (s / (stirrups - 1)) * height;
    for (let i = 0; i < 4; i++) {
      const p = corners[i];
      const n = corners[(i + 1) % 4];
      out.push({ a: [p[0], y, p[2]], b: [n[0], y, n[2]], t: 0.022 });
    }
  }
  return out;
}
