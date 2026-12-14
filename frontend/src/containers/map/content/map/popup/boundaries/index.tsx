import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { useMap } from 'react-map-gl';

import { useRouter } from 'next/router';

import type { Feature } from 'geojson';
import { useAtom, useAtomValue } from 'jotai';
import { ChevronDown } from 'lucide-react';
import { useLocale, useTranslations } from 'next-intl';

import {
  Accordion,
  AccordionItem,
  AccordionContent,
  AccordionTrigger,
  AccordionHeader,
} from '@/components/ui/accordion';
import { PAGES } from '@/constants/pages';
import { useMapSearchParams, useSyncMapLayers } from '@/containers/map/content/map/sync-settings';
import { layersInteractiveIdsAtom, popupAtom } from '@/containers/map/store';
import useLocationName from '@/hooks/use-location-name';
import { FCWithMessages } from '@/types';
import { useGetLayers } from '@/types/generated/layer';
import { LayerTyped } from '@/types/layers';

import { EEZ_SOURCE, BOUNDARY_POPUP_PROPERTIES_BY_SOURCE } from '../constants';

import useFormattedStats from './hooks';
import StatCard from './StatCard';

const BoundariesPopup: FCWithMessages<{ layerSlug: string }> = ({ layerSlug }) => {
  const t = useTranslations('containers.map');
  const locale = useLocale();

  const [rendered, setRendered] = useState(false);

  const clickedPropertiesRef = useRef<Feature['properties'][]>([]);
  const { default: map } = useMap();

  const searchParams = useMapSearchParams();
  const [activeLayers] = useSyncMapLayers();

  const { push } = useRouter();

  const [popup, setPopup] = useAtom(popupAtom);
  const layersInteractiveIds = useAtomValue(layersInteractiveIdsAtom);

  const getLocationName = useLocationName();

  const { data, isFetching: isPending } = useGetLayers<{
    source: LayerTyped['config']['source'];
    environment: string;
  }>(
    {
      locale,
      // @ts-ignore
      fields: ['config', 'slug'],
      // TODO TECH 3174: Clean up slug, only needed to filter correct layers
      filters: {
        slug: {
          $eq: layerSlug,
        },
      },
      populate: {
        environment: {
          fields: ['slug'],
        },
      },
    },
    {
      query: {
        select: ({ data }) => ({
          source: (data[0] as LayerTyped)?.config?.source,
          environment: data[0]?.environment.slug,
        }),
      },
    }
  );

  let source = undefined;
  let environment = undefined;
  if (!isPending) {
    source = data?.source;
    environment = data?.environment;
  }

  // Every feature of this source under the click, so overlapping areas (a sea and the
  // Mediterranean Region) each get a stat card.
  const clickedProperties = useMemo(() => {
    if (source?.type === 'vector' && rendered && popup && map) {
      const point = map.project(popup.lngLat);

      // check if the point is outside the canvas
      if (
        point.x < 0 ||
        point.x > map.getCanvas().width ||
        point.y < 0 ||
        point.y > map.getCanvas().height
      ) {
        return clickedPropertiesRef.current;
      }

      clickedPropertiesRef.current = map
        .queryRenderedFeatures(point, { layers: layersInteractiveIds })
        .filter((feature) => feature.source === source.id)
        .map((feature) => feature.properties);
    }

    return clickedPropertiesRef.current;
  }, [popup, source, layersInteractiveIds, map, rendered]);

  const geometryData = clickedProperties[0];

  const locationCodes = useMemo(() => {
    const locKeys: string[] = BOUNDARY_POPUP_PROPERTIES_BY_SOURCE[source?.['id']]?.ids ?? [];
    const codes = clickedProperties.flatMap((properties) =>
      locKeys.map((key) => properties?.[key]).filter(Boolean)
    );

    return [...new Set<string>(codes)];
  }, [clickedProperties, source]);

  const localizedLocationName = useMemo(() => {
    const sourceId = source?.['id'];
    if (!geometryData || !sourceId) return undefined;

    if (sourceId === EEZ_SOURCE) {
      return geometryData[BOUNDARY_POPUP_PROPERTIES_BY_SOURCE[sourceId]?.name[locale]];
    }

    const code = locationCodes[0];
    const type = BOUNDARY_POPUP_PROPERTIES_BY_SOURCE[sourceId]?.locationType;

    if (!code || !type) return undefined;
    return getLocationName({ code, type });
  }, [geometryData, locale, source, locationCodes, getLocationName]);

  const [formattedStats, isFetching] = useFormattedStats(
    locationCodes,
    environment,
    !!geometryData
  );

  // handle renderer
  const handleMapRender = useCallback(() => {
    setRendered(map?.loaded() && map?.areTilesLoaded());
  }, [map]);

  const handleLocationSelected = useCallback(
    async (locationCode: string) => {
      await push(
        `${PAGES.progressTracker}/${locationCode.toUpperCase()}?${searchParams.toString()}`
      );
      setPopup({});
    },
    [push, searchParams, setPopup]
  );

  useEffect(() => {
    map?.on('render', handleMapRender);

    setRendered(map?.loaded() && map?.areTilesLoaded());

    return () => {
      map?.off('render', handleMapRender);
    };
  }, [map, handleMapRender]);

  // Close the tooltip if the layer that was clicked is not active anymore
  useEffect(() => {
    if (!activeLayers.includes(layerSlug)) {
      setPopup({});
    }
  }, [layerSlug, activeLayers, setPopup]);

  const renderStats = () => {
    return formattedStats.length === 1 ? (
      <StatCard
        environment={environment}
        formattedStat={formattedStats[0]}
        handleLocationSelected={handleLocationSelected}
        source={source}
      />
    ) : (
      <Accordion type="single" collapsible className="divide-y">
        {formattedStats.map((stat) => (
          <AccordionItem value={`item-${stat.iso}`} key={stat.iso}>
            <AccordionHeader>
              <AccordionTrigger className="text-m group flex grid w-[100%] grid-cols-6 justify-items-start gap-4 text-left">
                <span className="col-span-5 col-start-1 font-semibold">{stat.location}</span>
                <ChevronDown
                  aria-hidden
                  className="ease-&lsqb;cubic-bezier(0.87,_0,_0.13,_1)&rsqb; transition-transform duration-300 group-data-[state=open]:rotate-180"
                />
              </AccordionTrigger>
            </AccordionHeader>
            <AccordionContent className="text-xs">
              <StatCard
                environment={environment}
                formattedStat={stat}
                handleLocationSelected={handleLocationSelected}
                source={source}
              />
            </AccordionContent>
          </AccordionItem>
        ))}
      </Accordion>
    );
  };

  if (!geometryData) return null;

  return (
    <div className="flex flex-col gap-2">
      <h3 className="font-sans text-xl font-black">{localizedLocationName || '-'}</h3>
      {isFetching && <div className="my-4 text-center font-mono text-xl">{t('loading')}</div>}
      {!isFetching && !formattedStats && (
        <div className="my-4 text-center font-mono">{t('no-data-available')}</div>
      )}
      {!isFetching && !!formattedStats && renderStats()}
    </div>
  );
};

BoundariesPopup.messages = [
  'containers.map',
  // Required by the `useLocationName` hook (used inside `useFormattedStats`)
  'locations',
];

export default BoundariesPopup;
