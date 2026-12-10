import { useCallback } from 'react';

import { useLocale } from 'next-intl';

import { useSyncCustomRegion } from '@/containers/map/content/map/sync-settings';
import { useGetLocations } from '@/types/generated/location';
import { Location } from '@/types/generated/strapi.schemas';

type CustomRegionType = 'country' | 'sea';

const getCustomRegionType = (locationType: Location['type']): CustomRegionType =>
  // ABNJ, which has type 'highseas' gets lumped with country because it doesn't
  // overlap any EEZs
  locationType === 'sea' ? 'sea' : 'country';

export default function useCustomRegionType() {
  const locale = useLocale();
  const [customRegionLocations] = useSyncCustomRegion();
  const [firstCode] = customRegionLocations ?? [];

  const { data: firstLocationType, isInitialLoading } = useGetLocations<Location['type']>(
    {
      locale,
      // @ts-ignore
      fields: ['type'],
      filters: { code: firstCode },
    },
    { query: { enabled: !!firstCode, select: ({ data }) => data[0]?.type } }
  );

  const customRegionType = firstLocationType ? getCustomRegionType(firstLocationType) : null;

  const canAddToCustomRegion = useCallback(
    (locationType: Location['type']) =>
      !isInitialLoading &&
      (customRegionType === null || customRegionType === getCustomRegionType(locationType)),
    [isInitialLoading, customRegionType]
  );

  return { customRegionType, canAddToCustomRegion };
}
