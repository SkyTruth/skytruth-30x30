import type { QueryClient } from '@tanstack/react-query';
import axios from 'axios';
import type { Feature } from 'geojson';

import { fetchModelling, getModellingQueryKey } from '@/lib/utils/fetch-modelling';
import { getModellingLimitError, ModellingLimitError } from '@/lib/utils/modelling-limits';

/**
 * Validates a geometry by calling the analysis API via React Query's fetchQuery.
 * On success the result is cached under getModellingQueryKey so the Modelling
 * component gets a cache hit and avoids a duplicate request.
 */
export async function validateGeometryForModelling(
  queryClient: QueryClient,
  tab: string,
  layerId: string,
  feature: Feature,
  // TODO: TECH-3876, clean up the use_cb_api feature flag: remove this parameter
  isCbApiActive: boolean
): Promise<{ valid: boolean; limitError?: ModellingLimitError }> {
  try {
    await queryClient.fetchQuery(
      getModellingQueryKey(tab, layerId, isCbApiActive),
      () => fetchModelling(tab, feature, isCbApiActive),
      {
        staleTime: Infinity,
        retry: false,
      }
    );
    return { valid: true };
  } catch (error) {
    const limitError = getModellingLimitError(error);
    if (limitError) {
      return { valid: false, limitError };
    }
    if (axios.isAxiosError(error) && error.response?.status === 400) {
      const data = error.response.data;
      if (typeof data === 'string' && data.includes('Invalid geometry')) {
        return { valid: false };
      }
      if (typeof data === 'object' && data !== null) {
        const message =
          (data as Record<string, unknown>).message ?? (data as Record<string, unknown>).error;
        if (typeof message === 'string' && message.includes('Invalid geometry')) {
          return { valid: false };
        }
      }
    }
    // Network errors, 500s, etc. — let the modelling component handle these later
    return { valid: true };
  }
}
