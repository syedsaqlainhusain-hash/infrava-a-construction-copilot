"use client";

import * as React from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { Struts, rebarCage, type Strut } from "./struts";

const CONCRETE = "#333e4c";
const CONCRETE_TOP = "#3d4856";

type Floor = {
  y: number;
  index: number;
  /** cast = finished slab, forming = shuttering only, planned = rebar outline */
  state: "cast" | "forming" | "planned";
};

/**
 * A building going up: cast slabs at the bottom, shuttering in the middle,
 * rebar outlines above. A teal sweep climbs the frame — that is the copilot
 * reading the site, and it is the one thing that moves.
 */
export function RisingTower({
  floors = 11,
  cast = 7,
  footprint = [3.4, 2.6] as [number, number],
  floorHeight = 0.62,
  position = [0, 0, 0] as [number, number, number],
  animate = true,
  scanColor = "#3fc3ae",
}: {
  floors?: number;
  cast?: number;
  footprint?: [number, number];
  floorHeight?: number;
  position?: [number, number, number];
  animate?: boolean;
  scanColor?: string;
}) {
  const [w, d] = footprint;
  const total = floors * floorHeight;

  const plan = React.useMemo<Floor[]>(
    () =>
      Array.from({ length: floors }, (_, i) => ({
        index: i,
        y: (i + 1) * floorHeight,
        state: i < cast ? "cast" : i < cast + 2 ? "forming" : "planned",
      })),
    [floors, cast, floorHeight],
  );

  // Column grid: 3 x 2 bays.
  const columnXs = React.useMemo(() => [-w / 2 + 0.3, 0, w / 2 - 0.3], [w]);
  const columnZs = React.useMemo(() => [-d / 2 + 0.3, d / 2 - 0.3], [d]);

  const columns = React.useMemo<Strut[]>(() => {
    const out: Strut[] = [];
    const top = cast * floorHeight + floorHeight * 1.2;
    for (const x of columnXs)
      for (const z of columnZs) out.push({ a: [x, 0, z], b: [x, top, z], t: 0.17 });
    return out;
  }, [columnXs, columnZs, cast, floorHeight]);

  const cages = React.useMemo<Strut[]>(() => {
    const out: Strut[] = [];
    const base = cast * floorHeight + floorHeight * 1.2;
    const h = total - base;
    if (h <= 0) return out;
    for (const x of columnXs)
      for (const z of columnZs) {
        const c = rebarCage({ width: 0.2, height: h, bars: 4, stirrups: Math.max(3, Math.round(h * 4)) });
        for (const s of c)
          out.push({
            a: [s.a[0] + x, s.a[1] + base, s.a[2] + z],
            b: [s.b[0] + x, s.b[1] + base, s.b[2] + z],
            t: s.t,
          });
      }
    return out;
  }, [columnXs, columnZs, cast, floorHeight, total]);

  const outlines = React.useMemo<Strut[]>(() => {
    const out: Strut[] = [];
    const hw = w / 2;
    const hd = d / 2;
    for (const f of plan) {
      if (f.state === "cast") continue;
      const c: [number, number, number][] = [
        [-hw, f.y, -hd],
        [hw, f.y, -hd],
        [hw, f.y, hd],
        [-hw, f.y, hd],
      ];
      for (let i = 0; i < 4; i++) out.push({ a: c[i], b: c[(i + 1) % 4], t: 0.035 });
    }
    return out;
  }, [plan, w, d]);

  const sweep = React.useRef<THREE.Mesh>(null);
  const sweepMat = React.useRef<THREE.MeshBasicMaterial>(null);

  useFrame((state) => {
    if (!animate || !sweep.current || !sweepMat.current) return;
    const cycle = 7.5;
    const p = (state.clock.elapsedTime % cycle) / cycle;
    const eased = p * p * (3 - 2 * p);
    sweep.current.position.y = 0.12 + eased * total;
    // fade in at the bottom, out at the top
    sweepMat.current.opacity = Math.sin(p * Math.PI) * 0.5;
  });

  return (
    <group position={position}>
      {/* raft foundation */}
      <mesh position={[0, 0.07, 0]} receiveShadow castShadow>
        <boxGeometry args={[w + 0.7, 0.14, d + 0.7]} />
        <meshStandardMaterial color="#232c37" roughness={0.98} metalness={0.02} />
      </mesh>

      <Struts struts={columns} color={CONCRETE} roughness={0.92} metalness={0.05} />
      <Struts struts={cages} color="#8a7452" roughness={0.72} metalness={0.55} thickness={0.025} />
      <Struts
        struts={outlines}
        color="#6f80f5"
        roughness={0.4}
        metalness={0.2}
        emissive="#6f80f5"
        emissiveIntensity={0.55}
      />

      {/* core / lift shaft */}
      <mesh position={[0, (cast * floorHeight) / 2 + 0.14, 0]} castShadow receiveShadow>
        <boxGeometry args={[0.8, cast * floorHeight, 0.72]} />
        <meshStandardMaterial color="#2c3643" roughness={0.95} metalness={0.04} />
      </mesh>

      {plan.map((f) =>
        f.state === "planned" ? null : (
          <mesh key={f.index} position={[0, f.y, 0]} castShadow receiveShadow>
            <boxGeometry args={[w, 0.1, d]} />
            <meshStandardMaterial
              color={f.state === "cast" ? CONCRETE_TOP : "#4a4336"}
              roughness={f.state === "cast" ? 0.9 : 0.78}
              metalness={0.06}
              transparent={f.state === "forming"}
              opacity={f.state === "forming" ? 0.82 : 1}
            />
          </mesh>
        ),
      )}

      {/* the copilot's reading sweep */}
      <mesh ref={sweep} position={[0, 0.12, 0]} rotation={[-Math.PI / 2, 0, 0]}>
        <planeGeometry args={[w + 1.1, d + 1.1]} />
        <meshBasicMaterial
          ref={sweepMat}
          color={scanColor}
          transparent
          opacity={0.3}
          side={THREE.DoubleSide}
          depthWrite={false}
          blending={THREE.AdditiveBlending}
        />
      </mesh>
    </group>
  );
}
