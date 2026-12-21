import { useCallback } from 'react';

import { useTranslations } from 'next-intl';

import { getModellingLimitMessage, ModellingLimitError } from '@/lib/utils/modelling-limits';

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
