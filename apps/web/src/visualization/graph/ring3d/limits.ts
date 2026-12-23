/**
 * Loaded with the page (the 3D view itself loads on demand). Measured on an 8 GB
 * laptop with Intel graphics: 60 fps at 1,000 accounts at 1440x900, 46-55 fps at
 * 1920x1080. See docs/PERFORMANCE.md.
 */
export const MAX_3D_ACCOUNTS = 1000;

export const can3d = (accounts: number) => accounts <= MAX_3D_ACCOUNTS;
