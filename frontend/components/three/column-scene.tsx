"use client";

import * as React from "react";
import * as THREE from "three";
import { Canvas, useFrame } from "@react-three/fiber";
import { ContactShadows } from "@react-three/drei";
import { Struts, rebarCage } from "./struts";
import { usePrefersReducedMotion } from "./use-reduced-motion";

/** A reinforced column, half poured: rebar cage inside, concrete rising. */
function Column({ animate }: { animate: boolean }) {
  const group = React.useRef<THREE.Group>(null);
  const pour = React.useRef<THREE.Mesh>(null);

  const cage = React.useMemo(
    () => rebarCage({ width: 0.62, height: 3.1, bars: 8, stirrups: 13 }),
    [],
  );

  useFrame((state, delta) => {
    if (!animate) return;
    if (group.current) group.current.rotation.y += delta * 0.22;
    if (pour.current) {
      const t = state.clock.elapsedTime;
      const h = 1.05 + Math.sin(t * 0.33) * 0.55;
      pour.current.scale.y = h;
      pour.current.position.y = h / 2;
    }
  });

  return (
    <group ref={group} position={[0, -1.5, 0]}>
      <mesh position={[0, -0.09, 0]} receiveShadow castShadow>
        <boxGeometry args={[1.5, 0.18, 1.5]} />
        <meshStandardMaterial color="#232c37" roughness={0.98} metalness={0.02} />
      </mesh>

      <Struts
        struts={cage}
        color="#b08c52"
        roughness={0.62}
        metalness={0.72}
        emissive="#e9ab4e"
        emissiveIntensity={0.12}
      />

      {/* poured concrete, translucent so the cage reads through it */}
      <mesh ref={pour} position={[0, 0.6, 0]} castShadow>
        <boxGeometry args={[0.78, 1, 0.78]} />
        <meshStandardMaterial
          color="#45515f"
          roughness={0.95}
          metalness={0.03}
          transparent
          opacity={0.9}
        />
      </mesh>

      {/* shuttering, two faces only, so the section stays legible */}
      {[
        [0.46, 0, 0, 0],
        [0, 0, 0.46, Math.PI / 2],
      ].map(([x, , z, ry], i) => (
        <mesh key={i} position={[x, 1.55, z]} rotation={[0, ry, 0]}>
          <boxGeometry args={[0.04, 3.1, 0.92]} />
          <meshStandardMaterial color="#5c4e38" roughness={0.96} metalness={0.02} transparent opacity={0.55} />
        </mesh>
      ))}
    </group>
  );
}

export default function ColumnScene() {
  const reduced = usePrefersReducedMotion();
  const animate = !reduced;

  return (
    <Canvas
      shadows
      dpr={[1, 1.5]}
      frameloop={animate ? "always" : "demand"}
      camera={{ position: [4.2, 1.9, 4.9], fov: 34 }}
      gl={{ antialias: true, alpha: true }}
    >
      <ambientLight intensity={0.85} color="#aebfd0" />
      <hemisphereLight args={["#8fa8c4", "#2a2318", 0.9]} />
      <directionalLight position={[4, 7, 3]} intensity={2.3} color="#ffe3b8" castShadow shadow-mapSize={[512, 512]} />
      <directionalLight position={[-4, 2, -4]} intensity={1.3} color="#7d8cf7" />
      <React.Suspense fallback={null}>
        <Column animate={animate} />
        <ContactShadows position={[0, -1.6, 0]} opacity={0.5} scale={9} blur={2.4} far={5} />
      </React.Suspense>
    </Canvas>
  );
}
