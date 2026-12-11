"use client";

import * as React from "react";
import { Struts, scaffold, type Strut } from "./struts";

/** Pallets of cement bags — the material reconciliation agent's subject matter. */
export function CementPallets({
  position = [0, 0, 0] as [number, number, number],
  rows = 3,
}: {
  position?: [number, number, number];
  rows?: number;
}) {
  const bags = React.useMemo(() => {
    const out: { p: [number, number, number]; r: number }[] = [];
    for (let r = 0; r < rows; r++) {
      const count = 4 - Math.floor(r / 2);
      for (let i = 0; i < count; i++) {
        out.push({
          p: [i * 0.3 - (count - 1) * 0.15, 0.1 + r * 0.13, (r % 2) * 0.04],
          r: (r % 2 === 0 ? 0 : Math.PI / 2) + (i % 2) * 0.05,
        });
      }
    }
    return out;
  }, [rows]);

  return (
    <group position={position}>
      <mesh position={[0, 0.03, 0]} receiveShadow castShadow>
        <boxGeometry args={[1.5, 0.06, 0.95]} />
        <meshStandardMaterial color="#4a3f30" roughness={0.98} metalness={0.02} />
      </mesh>
      {bags.map((b, i) => (
        <mesh key={i} position={b.p} rotation={[0, b.r, 0]} castShadow>
          <boxGeometry args={[0.52, 0.13, 0.3]} />
          <meshStandardMaterial color="#9aa4ae" roughness={0.95} metalness={0.02} />
        </mesh>
      ))}
    </group>
  );
}

/** Conical heap of sand or aggregate. */
export function Heap({
  position = [0, 0, 0] as [number, number, number],
  radius = 0.95,
  height = 0.55,
  color = "#8d7a5c",
}: {
  position?: [number, number, number];
  radius?: number;
  height?: number;
  color?: string;
}) {
  return (
    <mesh position={[position[0], position[1] + height / 2, position[2]]} castShadow receiveShadow>
      <coneGeometry args={[radius, height, 22]} />
      <meshStandardMaterial color={color} roughness={1} metalness={0} flatShading />
    </mesh>
  );
}

/** Bundle of steel pipes, stacked in a pyramid. */
export function PipeStack({
  position = [0, 0, 0] as [number, number, number],
}: {
  position?: [number, number, number];
}) {
  const pipes = React.useMemo(() => {
    const out: [number, number, number][] = [];
    const r = 0.1;
    for (let row = 0; row < 3; row++) {
      const n = 4 - row;
      for (let i = 0; i < n; i++) {
        out.push([0, r + row * r * 1.72, i * r * 2 - (n - 1) * r + row * 0]);
      }
    }
    return out;
  }, []);

  return (
    <group position={position}>
      {pipes.map((p, i) => (
        <mesh key={i} position={p} rotation={[0, 0, Math.PI / 2]} castShadow>
          <cylinderGeometry args={[0.1, 0.1, 1.8, 14]} />
          <meshStandardMaterial color="#7e8b99" roughness={0.42} metalness={0.9} />
        </mesh>
      ))}
    </group>
  );
}

/** Scaffolded low-rise block beside the tower. */
export function ScaffoldedBlock({
  position = [0, 0, 0] as [number, number, number],
  rotation = 0,
}: {
  position?: [number, number, number];
  rotation?: number;
}) {
  const frame = React.useMemo<Strut[]>(
    () => scaffold({ width: 2.6, height: 1.9, depth: 0.42, lifts: 3, bays: 3 }),
    [],
  );
  const planks = React.useMemo(() => [0.63, 1.26, 1.9], []);

  return (
    <group position={position} rotation={[0, rotation, 0]}>
      <mesh position={[1.3, 0.95, -0.75]} castShadow receiveShadow>
        <boxGeometry args={[2.6, 1.9, 1.5]} />
        <meshStandardMaterial color="#2f3946" roughness={0.94} metalness={0.04} />
      </mesh>
      <Struts struts={frame} color="#9fa9b4" roughness={0.45} metalness={0.8} />
      {planks.map((y, i) => (
        <mesh key={i} position={[1.3, y + 0.03, 0.21]} castShadow>
          <boxGeometry args={[2.6, 0.05, 0.42]} />
          <meshStandardMaterial color="#6b5c43" roughness={0.96} metalness={0.02} />
        </mesh>
      ))}
    </group>
  );
}
