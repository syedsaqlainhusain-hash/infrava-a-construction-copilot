"use client";

import * as React from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { ContactShadows, Grid } from "@react-three/drei";
import { TowerCrane } from "./tower-crane";
import { RisingTower } from "./rising-tower";
import { CementPallets, Heap, PipeStack, ScaffoldedBlock } from "./site-props";
import { CAMERA } from "./camera-presets";

/**
 * Eases the camera toward the pointer so the site feels like a held object.
 * The camera is read off the frame state and nudged in place — that mutation
 * is how react-three-fiber drives a camera, and the Canvas has already put it
 * at `origin` via its `camera` prop.
 */
function CameraRig({
  origin,
  target,
  strength = 1,
  enabled = true,
}: {
  origin: [number, number, number];
  target: [number, number, number];
  strength?: number;
  enabled?: boolean;
}) {
  const look = React.useMemo(() => new THREE.Vector3(...target), [target]);

  useFrame((state, delta) => {
    const camera = state.camera;
    if (enabled) {
      const px = state.pointer.x * 1.5 * strength;
      const py = state.pointer.y * 0.8 * strength;
      const k = 1 - Math.pow(0.0015, delta);
      camera.position.x += (origin[0] + px - camera.position.x) * k;
      camera.position.y += (origin[1] + py - camera.position.y) * k;
    }
    camera.lookAt(look);
  });

  return null;
}

function Lighting() {
  return (
    <>
      <ambientLight intensity={1.25} color="#a9bdd1" />
      {/* sky/ground hemisphere keeps the dark side of every member readable */}
      <hemisphereLight args={["#9db7d2", "#3a3022", 1.7]} />
      {/* key: late-afternoon sun */}
      <directionalLight
        position={[7.5, 13, 6]}
        intensity={3.6}
        color="#ffe3b8"
        castShadow
        shadow-mapSize={[1024, 1024]}
        shadow-bias={-0.0008}
      >
        <orthographicCamera attach="shadow-camera" args={[-14, 14, 14, -14, 0.1, 42]} />
      </directionalLight>
      {/* rim: dusk sky from behind, keeps edges readable against the dark page */}
      <directionalLight position={[-9, 6, -8]} intensity={2.1} color="#7d8cf7" />
      {/* bounce: brass ground light so the lower half never goes muddy */}
      <pointLight position={[2.5, 1.2, 4]} intensity={16} distance={14} decay={2} color="#f0b254" />
      {/* fill from the viewer's side: without it the faces we actually see
          fall into shadow against an almost-black page */}
      <directionalLight position={[6, 5, 14]} intensity={1.1} color="#cfe0f0" />
    </>
  );
}

export type SiteSceneProps = {
  animate?: boolean;
  /** `hero` is the full site; `compact` is the dashboard widget. */
  variant?: "hero" | "compact";
  castFloors?: number;
};

export function SiteScene({ animate = true, variant = "hero", castFloors = 7 }: SiteSceneProps) {
  const compact = variant === "compact";
  const preset = CAMERA[variant];

  return (
    <>
      <color attach="background" args={["#070b10"]} />
      <fog attach="fog" args={["#070b10", compact ? 16 : 19, compact ? 38 : 48]} />

      <CameraRig
        origin={preset.position}
        target={preset.target}
        strength={preset.strength}
        enabled={animate}
      />

      <Lighting />

      <group position={[3.0, -0.4, 0]}>
        <RisingTower
          position={[-0.4, 0, 0]}
          floors={compact ? 9 : 11}
          cast={castFloors}
          footprint={[3.4, 2.6]}
          animate={animate}
        />

        <TowerCrane
          position={[3.6, 0, -1.9]}
          mastHeight={compact ? 6.6 : 7.6}
          jibLength={compact ? 5.6 : 6.6}
          animate={animate}
        />

        {!compact && (
          <>
            <ScaffoldedBlock position={[4.6, 0, -0.9]} rotation={-0.5} />
            <PipeStack position={[0.4, 0, 3.9]} />
          </>
        )}

        <CementPallets position={[2.3, 0, 3.6]} rows={compact ? 2 : 3} />
        <Heap position={[4.2, 0, 3.3]} radius={0.95} height={0.6} color="#95815f" />
        <Heap position={[-1.5, 0, 2.9]} radius={0.78} height={0.46} color="#6c737b" />

        {/* ground: matte plane, then a blueprint grid that fades out */}
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.01, 0]} receiveShadow>
          <planeGeometry args={[80, 80]} />
          <meshStandardMaterial color="#222d3a" roughness={0.94} metalness={0.04} />
        </mesh>

        <Grid
          position={[0, 0.002, 0]}
          args={[60, 60]}
          cellSize={0.6}
          cellThickness={0.5}
          cellColor="#36485c"
          sectionSize={3}
          sectionThickness={1}
          sectionColor="#5b84a3"
          fadeDistance={compact ? 30 : 36}
          fadeStrength={1.6}
          infiniteGrid
        />

        <ContactShadows
          position={[0, 0.01, 0]}
          opacity={0.5}
          scale={26}
          blur={2.6}
          far={9}
          resolution={512}
          color="#000000"
        />
      </group>
    </>
  );
}
