import { useCallback, useEffect, useMemo, useRef } from 'react';

import { useRouter } from 'next/router';

import { usePreviousImmediate } from 'rooks';

import { useSyncMapLayers } from '@/containers/map/content/map/sync-settings';
import { useSyncMapContentSettings } from '@/containers/map/sync-settings';
import { Location } from '@/types/generated/strapi.schemas';

import useDatasetsByEnvironment from './use-datasets-by-environment';

export const NO_LAYERS: string[] = [];

export const BOUNDARY_LAYER_SLUGS: Record<
  'region' | 'country' | 'sea',
  Record<'terrestrial' | 'marine', string[]>
> = {
  region: { terrestrial: ['trr'], marine: ['mrr'] },
  country: { terrestrial: ['cnt'], marine: ['eez'] },
  sea: { terrestrial: ['bow'], marine: ['bow'] },
};

const getBoundaryLayerSlugs = (locationType: string, tab: string): string[] => {
  const layers = BOUNDARY_LAYER_SLUGS[locationType];
  if (!layers) return [];
  if (tab === 'summary') return [...new Set([...layers.terrestrial, ...layers.marine])];
  return layers[tab] ?? [];
};

type MapDefaultLayersOptions = {
  /** Its boundary layers for the current tab go on top of the map */
  location?: Pick<Location, 'code' | 'type'>;
  /** Kept on tab switch, but only if already on the map */
  layersToKeep?: string[];
};

export default function useMapDefaultLayers({
  location,
  layersToKeep = NO_LAYERS,
}: MapDefaultLayersOptions = {}) {
  const { query } = useRouter();
  const { locationCode = 'GLOB' } = query;

  const [, setMapLayers] = useSyncMapLayers();
  const [{ tab }] = useSyncMapContentSettings();

  const previousTab = usePreviousImmediate(tab);

  const [datasets] = useDatasetsByEnvironment();

  const hasInitialLayersParamRef = useRef(query.layers !== undefined);
  const hasSetInitialDefaultsRef = useRef(false);
  const previousLocationCodeRef = useRef(locationCode);
  const pendingLocationChangeRef = useRef(false);

  const boundaryLayerSlugs = useMemo(
    () => getBoundaryLayerSlugs(location?.type, tab),
    [location?.type, tab]
  );

  const defaultLayerSlugs = useMemo(() => {
    const datasetsDefaultLayerIds = (datasets = []) => {
      return datasets.reduce((acc, dataset) => {
        const layersData = dataset?.layers;

        const defaultLayerSlugs = layersData.reduce(
          (acc, layers) => (layers?.default ? [...acc, layers.slug] : acc),
          []
        );
        return [...acc, ...defaultLayerSlugs];
      }, []);
    };

    return {
      terrestrial: datasetsDefaultLayerIds(datasets.terrestrial),
      marine: datasetsDefaultLayerIds(datasets.marine),
      basemap: datasetsDefaultLayerIds(datasets.basemap),
    };
  }, [datasets]);

  const getDefaultLayersForTab = useCallback(
    (tabName: string) => {
      switch (tabName) {
        case 'summary':
          return ['terrestrial', 'marine', 'basemap'].reduce(
            (slugs: string[], dataset) => [...slugs, ...defaultLayerSlugs[dataset]],
            []
          );
        case 'terrestrial':
          return defaultLayerSlugs.terrestrial;
        case 'marine':
          return defaultLayerSlugs.marine;
        default:
          return [];
      }
    },
    [defaultLayerSlugs]
  );

  // Initial page load set for default map layers. Only fires if the layers query param is
  // missing, so an empty param (all layers turned off) is kept
  useEffect(() => {
    if (hasSetInitialDefaultsRef.current) return;
    if (datasets.terrestrial === undefined && datasets.marine === undefined) {
      return; // datasets not yet loaded
    }

    hasSetInitialDefaultsRef.current = true;

    if (hasInitialLayersParamRef.current) {
      // URL already had layers when the page loaded — respect the user's state.
      return;
    }

    setMapLayers(getDefaultLayersForTab(tab));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [defaultLayerSlugs]);
  // Intentionally excludes `tab` since this is to catch only the initial map load
  // and Conservation builder forces tab to a new state often while data is fetching

  // Sets default map layers on tab switch, only runs after above initial set-up has run
  useEffect(() => {
    if (!hasSetInitialDefaultsRef.current) return;

    if (tab !== previousTab && !!previousTab) {
      const defaultLayers = getDefaultLayersForTab(tab);
      setMapLayers((activeLayers) => {
        const keptLayers = activeLayers.filter((slug) => layersToKeep.includes(slug));
        return [...new Set([...boundaryLayerSlugs, ...keptLayers, ...defaultLayers])];
      });
    }
  }, [
    tab,
    previousTab,
    layersToKeep,
    boundaryLayerSlugs,
    defaultLayerSlugs,
    setMapLayers,
    getDefaultLayersForTab,
  ]);

  // Puts the location's boundary layers on top once a newly navigated-to location has loaded
  useEffect(() => {
    if (locationCode !== previousLocationCodeRef.current) {
      pendingLocationChangeRef.current = true;
    }
    previousLocationCodeRef.current = locationCode;

    if (!pendingLocationChangeRef.current || location?.code !== locationCode) return;
    pendingLocationChangeRef.current = false;

    if (!boundaryLayerSlugs.length) return;

    setMapLayers((activeLayers) => [
      ...boundaryLayerSlugs,
      ...activeLayers.filter((slug) => !boundaryLayerSlugs.includes(slug)),
    ]);
  }, [locationCode, location?.code, boundaryLayerSlugs, setMapLayers]);
}
