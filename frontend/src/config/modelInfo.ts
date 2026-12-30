/**
 * Headline model result shown in the top bar.
 * Crowd-level accuracy of the LightGBM model on the unseen November month
 * (see backend training report). The data is generated from real Chennai
 * patterns, so the UI must always say so next to this number.
 */
export const MODEL_ACCURACY = {
  crowdLevelPct: 96.8,
  testSet: 'unseen month of generated data',
} as const;
