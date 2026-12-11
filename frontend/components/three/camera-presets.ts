export type CameraPreset = {
  position: [number, number, number];
  target: [number, number, number];
  fov: number;
  /** How far the camera drifts with the pointer. */
  strength: number;
};

/** One source of truth: the Canvas sets the start position, the rig eases from it. */
export const CAMERA: Record<"hero" | "compact", CameraPreset> = {
  // The hero site sits in the right half of the screen so the headline
  // column on the left stays clear of it.
  hero: { position: [15.0, 8.0, 21.0], target: [4.2, 4.0, 0], fov: 33, strength: 1 },
  compact: { position: [10.5, 7.2, 14.5], target: [0.4, 3, 0], fov: 32, strength: 0.4 },
};
