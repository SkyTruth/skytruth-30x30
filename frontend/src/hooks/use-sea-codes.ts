import { useLocale } from 'next-intl';

import { useGetLocations } from '@/types/generated/location';
import { LocationListResponse } from '@/types/generated/strapi.schemas';

// Kept outside the hook, so react-query keeps returning the same Set between renders
const NO_LOCATIONS: LocationListResponse = { data: [] };
const selectSeaCodes = ({ data }: LocationListResponse) => new Set(data.map(({ code }) => code));

export default function useSeaCodes(locationCodes: string[]) {
  const locale = useLocale();

  return useGetLocations<Set<string>>(
    {
      locale,
      // @ts-ignore
      fields: ['code'],
      filters: {
        code: {
          $in: locationCodes,
        },
        type: {
          $eq: 'sea',
        },
      },
      'pagination[limit]': locationCodes.length,
    },
    {
      query: {
        enabled: locationCodes.length > 0,
        select: selectSeaCodes,
        placeholderData: NO_LOCATIONS,
      },
    }
  );
}
