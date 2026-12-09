import { isAxiosError } from 'axios';

const MODELLING_LIMIT_CODES = [
  'area-too-large',
  'too-many-vertices',
  'too-wide',
  'request-too-large',
] as const;

type ModellingLimitCode = (typeof MODELLING_LIMIT_CODES)[number];

export type ModellingLimitError = {
  code: ModellingLimitCode;
  // The measured area, vertex count or longitude span; cb_api doesn't measure an oversized
  // request body
  value?: number;
  limit: number;
};

const isModellingLimitCode = (code: unknown): code is ModellingLimitCode =>
  MODELLING_LIMIT_CODES.includes(code as ModellingLimitCode);

/**
 * The limit a cb_api request failed on, or null when it failed for any other reason
 */
export const getModellingLimitError = (error: unknown): ModellingLimitError | null => {
  if (!isAxiosError(error)) return null;

  const data: unknown = error.response?.data;
  if (typeof data !== 'object' || data === null) return null;

  const { code, value, limit } = data as Record<string, unknown>;
  if (!isModellingLimitCode(code) || typeof limit !== 'number') return null;

  return { code, limit, ...(typeof value === 'number' && { value }) };
};

export const getModellingLimitMessage = ({ code, value, limit }: ModellingLimitError) => ({
  key: `${code}-error` as const,
  values: { value: value ?? 0, limit },
});
