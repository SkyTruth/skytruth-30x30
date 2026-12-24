import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { useMap } from 'react-map-gl';

import { useAtomValue } from 'jotai';
import { useLocale } from 'next-intl';

import { protectedAreaPopupImpressed } from '@/components/analytics/heap';
import { layersInteractiveAtom, layersInteractiveIdsAtom, popupAtom } from '@/containers/map/store';
import { useFeatureFlag } from '@/hooks/use-feature-flag';
import useLocationName from '@/hooks/use-location-name';
import { useGetLayers } from '@/types/generated/layer';
import { useGetMpaaEstablishmentStages } from '@/types/generated/mpaa-establishment-stage';
import { useGetMpaaProtectionLevels } from '@/types/generated/mpaa-protection-level';
import { useGetPas } from '@/types/generated/pa';
import { Pa } from '@/types/generated/strapi.schemas';
import { LayerTyped } from '@/types/layers';

import { MergedPa, mergeProtectedAreas } from './merge-PAs';
import { ClickedPa, clickedPaKey, letterParcelId, readClickedPa } from './parse-tile-click';

type ProtectedAreasClick = {
  // The click these areas belong to; until the map settles they can be a previous click's.
  popup?: unknown;
  clicked: ClickedPa[];
  layerSlugs: string[];
};

/**
 * The protected areas under the click point, across every protected-area layer.
 * indicated by a popup @@type of ProtectedAreaPopup in the interaction_config
 * on the layer in the DB
 */
export const useClickedProtectedAreas = (): ProtectedAreasClick => {
  const locale = useLocale();
  const { default: map } = useMap();
  const popup = useAtomValue(popupAtom);
  const layersInteractive = useAtomValue(layersInteractiveAtom);
  const layersInteractiveIds = useAtomValue(layersInteractiveIdsAtom);

  const [rendered, setRendered] = useState(false);
  const lastClick = useRef<ProtectedAreasClick>({ clicked: [], layerSlugs: [] });

  const slugByStyleIdQuery = useGetLayers<Record<string, string>>(
    {
      // eslint-disable-next-line @typescript-eslint/ban-ts-comment
      // @ts-ignore
      locale,
      filters: {
        slug: {
          $in: layersInteractive,
        },
      },
    },
    {
      query: {
        enabled: layersInteractive.length > 0,
        select: ({ data }) =>
          Object.fromEntries(
            (data as LayerTyped[])
              .filter(
                (layer) =>
                  layer.interaction_config?.['@@type'] === 'ProtectedAreaPopup' &&
                  layer.config?.source?.type === 'vector'
              )
              .flatMap(({ slug, config }) => config.styles.map(({ id }) => [id, slug]))
          ),
      },
    }
  );

  const handleMapRender = useCallback(() => {
    setRendered(map?.loaded() && map?.areTilesLoaded());
  }, [map]);

  useEffect(() => {
    map?.on('render', handleMapRender);

    setRendered(map?.loaded() && map?.areTilesLoaded());

    return () => {
      map?.off('render', handleMapRender);
    };
  }, [map, handleMapRender]);

  return useMemo(() => {
    const slugByStyleId = slugByStyleIdQuery.data;

    if (slugByStyleId && rendered && popup && map) {
      const point = map.project(popup.lngLat);

      // check if the point is outside the canvas
      if (
        point.x < 0 ||
        point.x > map.getCanvas().width ||
        point.y < 0 ||
        point.y > map.getCanvas().height
      ) {
        return lastClick.current;
      }
      const features = map
        .queryRenderedFeatures(point, {
          layers: layersInteractiveIds,
        })
        .filter((feature) => slugByStyleId[feature.layer.id]);

      // The same parcel can appear under several layers and across tile boundaries.
      const seen = new Set<string>();
      const clicked = features
        .map((feature) => readClickedPa(feature.properties))
        .filter((pa) => {
          const key = clickedPaKey(pa);
          if (!key || seen.has(key)) return false;
          seen.add(key);
          return true;
        });

      if (clicked.length) {
        const layerSlugs = [
          ...new Set(features.map((feature) => slugByStyleId[feature.layer.id])),
        ].sort();
        lastClick.current = { popup, clicked, layerSlugs };
      }
    }

    return lastClick.current;
  }, [popup, slugByStyleIdQuery.data, layersInteractiveIds, map, rendered]);
};

/** The `/pas` rows for the clicked parcels, sites without a parcel id, and zones. */
export const useProtectedAreaRecords = (clicked: ClickedPa[]) => {
  const filters = useMemo(() => {
    // An unsuffixed site can still have MPAtlas rows filed under the letter ids
    // it had before the WDPCA merged its parcels, so fetch all of its rows.
    const isWholeSite = (pa: ClickedPa) => !pa.wdpaPId || pa.wdpaPId === pa.wdpaid;
    const parcelIds = clicked
      .flatMap((pa) =>
        pa.wdpaPId && !isWholeSite(pa) ? [pa.wdpaPId, letterParcelId(pa.wdpaPId), pa.wdpaid] : []
      )
      .filter(Boolean);
    const siteIds = clicked
      .filter(isWholeSite)
      .map((pa) => pa.wdpaid)
      .filter(Boolean);
    const zoneIds = clicked.map((pa) => pa.zoneId).filter(Boolean);

    return {
      $or: [
        parcelIds.length > 0 && { wdpa_p_id: { $in: parcelIds } },
        siteIds.length > 0 && { wdpaid: { $in: siteIds } },
        zoneIds.length > 0 && { zone_id: { $in: zoneIds } },
      ].filter(Boolean),
    };
  }, [clicked]);

  const { data: rows, isFetching } = useGetPas<Pa[]>(
    {
      // @ts-ignore
      fields: ['name', 'area', 'wdpaid', 'wdpa_p_id', 'zone_id'],
      // @ts-ignore
      populate: {
        protection_status: {
          fields: ['slug', 'name', 'locale'],
          populate: { localizations: { fields: ['slug', 'name', 'locale'] } },
        },
        mpaa_protection_level: {
          fields: ['slug', 'name', 'locale'],
          populate: { localizations: { fields: ['slug', 'name', 'locale'] } },
        },
        mpaa_establishment_stage: {
          fields: ['slug', 'name', 'locale'],
          populate: { localizations: { fields: ['slug', 'name', 'locale'] } },
        },
        iucn_category: {
          fields: ['slug', 'name', 'locale'],
          populate: { localizations: { fields: ['slug', 'name', 'locale'] } },
        },
        data_source: { fields: ['slug'] },
        environment: { fields: ['slug'] },
        location: { fields: ['code', 'type'] },
      },
      filters,
      'pagination[pageSize]': 100,
    },
    {
      query: {
        enabled: clicked.length > 0,
        select: ({ data }) => data,
      },
    }
  );

  return { rows, isFetching };
};

/** One card's worth of data per parcel, with MPAtlas-only zones built from the tile. */
export const useMergedProtectedAreas = (
  clicked: ClickedPa[],
  rows: Pa[] | undefined
): MergedPa[] => {
  const locale = useLocale();
  const getLocationName = useLocationName();
  const isIhoActive = useFeatureFlag('is_iho_active');

  const { data: protectionLevelNames } = useGetMpaaProtectionLevels<Record<string, string>>(
    {
      locale,
      // @ts-ignore
      fields: ['name', 'slug'],
    },
    {
      query: {
        select: ({ data }) => Object.fromEntries(data.map((level) => [level.slug, level.name])),
        placeholderData: { data: [] },
      },
    }
  );

  const { data: establishmentStageNames } = useGetMpaaEstablishmentStages<Record<string, string>>(
    {
      locale,
      // @ts-ignore
      fields: ['name', 'slug'],
    },
    {
      query: {
        select: ({ data }) => Object.fromEntries(data.map((stage) => [stage.slug, stage.name])),
        placeholderData: { data: [] },
      },
    }
  );

  return useMemo(
    () =>
      mergeProtectedAreas(rows ?? [], clicked, {
        locale,
        getLocationName,
        isIhoActive: Boolean(isIhoActive),
        protectionLevelNames,
        establishmentStageNames,
      }),
    [
      rows,
      clicked,
      locale,
      getLocationName,
      isIhoActive,
      protectionLevelNames,
      establishmentStageNames,
    ]
  );
};

// Outside the hook because switching layers in the popup remounts it.
let lastReportedPopup: unknown;

/** Reports each click to Heap once, when its cards have loaded. */
export const useProtectedAreaPopupImpressed = (
  { popup: clickedPopup, layerSlugs }: ProtectedAreasClick,
  cards: MergedPa[],
  isFetching: boolean
) => {
  const popup = useAtomValue(popupAtom);

  useEffect(() => {
    if (isFetching || popup !== clickedPopup || popup === lastReportedPopup) return;

    lastReportedPopup = popup;
    protectedAreaPopupImpressed({
      layers: layerSlugs,
      card_count: cards.length,
      has_zone_list: cards.some((pa) => pa.zones),
    });
  }, [popup, clickedPopup, layerSlugs, cards, isFetching]);
};
