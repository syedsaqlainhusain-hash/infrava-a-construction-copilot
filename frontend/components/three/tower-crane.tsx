"use client";

import * as React from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { Struts, latticeMast, trussJib, type Strut } from "./struts";

const STEEL = "#8b97a6";
const BRASS = "#e9ab4e";

/**
 * Tower crane: lattice mast, slewing top with jib and counter-jib, a trolley
 * that runs out along the jib and a hook block on a cable. The whole top
 * assembly slews slowly; nothing here is interactive, it just lives.
 */
export function TowerCrane({
  mastHeight = 7.2,
  jibLength = 6.4,
  position = [0, 0, 0],
  rotationSpeed = 0.055,
  animate = true,
}: {
  mastHeight?: number;
  jibLength?: number;
  position?: [number, number, number];
  rotationSpeed?: number;
  animate?: boolean;
}) {
  const slew = React.useRef<THREE.Group>(null);
  const trolley = React.useRef<THREE.Group>(null);
  const hook = React.useRef<THREE.Group>(null);
  const cable = React.useRef<THREE.Mesh>(null);

  const mast = React.useMemo(
    () => latticeMast({ width: 0.78, height: mastHeight, segments: Math.round(mastHeight / 0.78) }),
    [mastHeight],
  );

  const jib = React.useMemo(
    () => trussJib({ length: jibLength, width: 0.52, depth: 0.62, bays: Math.round(jibLength / 0.8), x0: 0.4 }),
    [jibLength],
  );

  const counterJib = React.useMemo(
    () => trussJib({ length: 2.2, width: 0.52, depth: 0.52, bays: 3, x0: -2.6 }),
    [],
  );

  // Pendant cables from the apex tower down to jib and counter-jib tips.
  const pendants = React.useMemo<Strut[]>(() => {
    const apex: [number, number, number] = [0, 1.95, 0];
    return [
      { a: apex, b: [jibLength * 0.52, 0.62, 0], t: 0.022 },
      { a: [jibLength * 0.52, 0.62, 0], b: [jibLength + 0.4, 0.5, 0], t: 0.022 },
      { a: apex, b: [-2.5, 0.52, 0], t: 0.022 },
      { a: [0, 0, -0.26], b: apex, t: 0.05 },
      { a: [0, 0, 0.26], b: apex, t: 0.05 },
      { a: [-0.26, 0, 0], b: apex, t: 0.05 },
      { a: [0.26, 0, 0], b: apex, t: 0.05 },
    ];
  }, [jibLength]);

  useFrame((state) => {
    if (!animate) return;
    const t = state.clock.elapsedTime;
    if (slew.current) {
      slew.current.rotation.y = t * rotationSpeed + Math.sin(t * 0.21) * 0.32;
    }
    // Trolley runs out and back on a slow sine; the hook follows with a lag.
    const travel = 1.6 + (Math.sin(t * 0.26) * 0.5 + 0.5) * (jibLength - 2.2);
    if (trolley.current) trolley.current.position.x = travel;
    const drop = 2.1 + Math.sin(t * 0.38) * 1.25;
    if (hook.current) {
      hook.current.position.set(travel, -drop, 0);
      hook.current.rotation.y = t * 0.5;
    }
    if (cable.current) {
      cable.current.position.set(travel, -drop / 2, 0);
      cable.current.scale.y = drop;
    }
  });

  return (
    <group position={position}>
      {/* concrete base */}
      <mesh position={[0, 0.16, 0]} receiveShadow castShadow>
        <boxGeometry args={[1.9, 0.32, 1.9]} />
        <meshStandardMaterial color="#2a3340" roughness={0.95} metalness={0.04} />
      </mesh>

      <group position={[0, 0.32, 0]}>
        <Struts struts={mast} color={STEEL} />
      </group>

      <group ref={slew} position={[0, mastHeight + 0.32, 0]}>
        {/* slewing ring */}
        <mesh position={[0, -0.1, 0]} castShadow>
          <cylinderGeometry args={[0.56, 0.56, 0.2, 24]} />
          <meshStandardMaterial color={BRASS} roughness={0.42} metalness={0.7} />
        </mesh>

        <Struts struts={jib} color={STEEL} />
        <Struts struts={counterJib} color={STEEL} />
        <Struts struts={pendants} color="#b9c4d1" thickness={0.022} />

        {/* operator cab */}
        <mesh position={[0.58, 0.42, 0]} castShadow>
          <boxGeometry args={[0.72, 0.6, 0.56]} />
          <meshStandardMaterial
            color="#20293a"
            roughness={0.2}
            metalness={0.3}
            emissive="#6f80f5"
            emissiveIntensity={0.28}
          />
        </mesh>

        {/* counterweights */}
        <mesh position={[-2.75, 0.1, 0]} castShadow>
          <boxGeometry args={[0.6, 0.76, 0.84]} />
          <meshStandardMaterial color="#39434f" roughness={0.92} metalness={0.05} />
        </mesh>

        {/* machinery deck */}
        <mesh position={[-1.5, 0.3, 0]} castShadow>
          <boxGeometry args={[1.5, 0.42, 0.62]} />
          <meshStandardMaterial color="#2d3744" roughness={0.6} metalness={0.3} />
        </mesh>

        <group ref={trolley} position={[2.2, 0, 0]}>
          <mesh castShadow>
            <boxGeometry args={[0.42, 0.2, 0.44]} />
            <meshStandardMaterial color={BRASS} roughness={0.45} metalness={0.65} />
          </mesh>
        </group>

        <mesh ref={cable} position={[2.2, -1.05, 0]}>
          <cylinderGeometry args={[0.013, 0.013, 1, 6]} />
          <meshStandardMaterial color="#cfd8e2" roughness={0.5} metalness={0.8} />
        </mesh>

        <group ref={hook} position={[2.2, -2.1, 0]}>
          <mesh castShadow>
            <boxGeometry args={[0.3, 0.2, 0.3]} />
            <meshStandardMaterial color={BRASS} roughness={0.4} metalness={0.8} />
          </mesh>
          {/* slung load: a bundle of rebar */}
          <mesh position={[0, -0.42, 0]} rotation={[0, 0.35, 0.06]} castShadow>
            <boxGeometry args={[1.5, 0.12, 0.2]} />
            <meshStandardMaterial color="#6e5a3f" roughness={0.85} metalness={0.4} />
          </mesh>
        </group>
      </group>
    </group>
  );
}
