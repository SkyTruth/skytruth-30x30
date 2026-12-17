import { useEffect, useRef } from 'react';

import { useRouter } from 'next/router';

import { useSyncMapLayers } from '@/containers/map/content/map/sync-settings';
import { useSyncMapContentSettings } from '@/containers/map/sync-settings';
import { Location } from '@/types/generated/strapi.schemas';

export const BOUNDARY_LAYER_SLUGS: Record<string, Record<'terrestrial' | 'marine', string[]>> = {
  region: { terrestrial: ['trr'], marine: ['mrr'] },
  country: { terrestrial: ['cnt'], marine: ['eez'] },
  sea: { terrestrial: ['bow'], marine: ['bow'] },
};

/**
 * When the user navigates to a country, region or body of water, turns on the boundary layers
 * for that location type and moves them to the top of the map
 */
export default function useMapLocationLayers(location: Pick<Location, 'code' | 'type'>) {
  const {
    query: { locationCode = 'GLOB' },
  } = useRouter();

  const [, setMapLayers] = useSyncMapLayers();
  const [{ tab }] = useSyncMapContentSettings();

  const previousLocationCodeRef = useRef(locationCode);
  const pendingLocationChangeRef = useRef(false);

  useEffect(() => {
    if (locationCode !== previousLocationCodeRef.current) {
      pendingLocationChangeRef.current = true;
    }
    previousLocationCodeRef.current = locationCode;

    if (!pendingLocationChangeRef.current || location?.code !== locationCode) return;
    pendingLocationChangeRef.current = false;

    const layers = BOUNDARY_LAYER_SLUGS[location.type];
    if (!layers) return;

    const boundarySlugs =
      tab === 'summary'
        ? [...new Set([...layers.terrestrial, ...layers.marine])]
        : (layers[tab] ?? []);

    setMapLayers((activeLayers) => [
      ...boundarySlugs,
      ...activeLayers.filter((slug) => !boundarySlugs.includes(slug)),
    ]);
  }, [locationCode, location, tab, setMapLayers]);
}
