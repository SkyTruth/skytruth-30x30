import { useCallback, useEffect, useMemo, useRef } from 'react';

import { useRouter } from 'next/router';

import { usePreviousImmediate } from 'rooks';

import { useSyncMapLayers } from '@/containers/map/content/map/sync-settings';
import { useSyncMapContentSettings } from '@/containers/map/sync-settings';

import useDatasetsByEnvironment from './use-datasets-by-environment';

export const NO_LAYERS_TO_KEEP: string[] = [];

export default function useMapDefaultLayers(layersToKeep = NO_LAYERS_TO_KEEP) {
  const [, setMapLayers] = useSyncMapLayers();
  const [{ tab }] = useSyncMapContentSettings();
  const { pathname, query } = useRouter();

  const previousTab = usePreviousImmediate(tab);
  const previousPathname = usePreviousImmediate(pathname);

  const [datasets] = useDatasetsByEnvironment();

  const hasInitialLayersParamRef = useRef(query.layers !== undefined);
  const hasSetInitialDefaultsRef = useRef(false);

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

  // Sets default map layers on tab switch, only runs after above initial set-up has run.
  // Skipped when the page changes, so switching between PT and CB keeps the layers
  useEffect(() => {
    if (!hasSetInitialDefaultsRef.current) return;

    if (tab !== previousTab && !!previousTab && pathname === previousPathname) {
      const defaultLayers = getDefaultLayersForTab(tab);
      setMapLayers((activeLayers) => {
        const keptLayers = activeLayers.filter((slug) => layersToKeep.includes(slug));
        return [...keptLayers, ...defaultLayers.filter((slug) => !keptLayers.includes(slug))];
      });
    }
  }, [
    tab,
    previousTab,
    pathname,
    previousPathname,
    layersToKeep,
    defaultLayerSlugs,
    setMapLayers,
    getDefaultLayersForTab,
  ]);
}
