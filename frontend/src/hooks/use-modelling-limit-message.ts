import { useCallback } from 'react';

import { useTranslations } from 'next-intl';

import { getModellingLimitMessage, ModellingLimitError } from '@/lib/utils/modelling-limits';

/**
 * Translates a cb_api limit error into the message shown under the draw and upload buttons
 */
export const useModellingLimitMessage = () => {
  const t = useTranslations('services.uploads');

  return useCallback(
    (error: ModellingLimitError) => {
      const { key, values } = getModellingLimitMessage(error);
      return t(key, values);
    },
    [t]
  );
};
