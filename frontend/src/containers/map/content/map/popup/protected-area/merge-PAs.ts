import type useLocationName from '@/hooks/use-location-name';
import { pickLocalized } from '@/lib/utils/pick-localized';
import { Pa } from '@/types/generated/strapi.schemas';

import {
  cardKey,
  ClickedPa,
  clickedCards,
  normalizeId,
  normalizeParcelId,
  paKeyOf,
  readTileLocations,
  resolveParcelId,
} from './parse-tile-click';

/**
 * One protected area, assembled from every `/pas` row sharing its parcel id
 * (or site id when there is no parcel): the Protected Planet row carries the
 * IUCN category, the MPAtlas row carries the MPAA protection level and zone id,
 * and transboundary sites contribute one row per country.
 */
export type MergedPa = {
  id: string;
  wdpaid: string;
  wdpaPId?: string;
  name?: string;
  area?: number;
  designation?: string;
  year?: string | number;
  protectionStatus?: { slug?: string; name?: string };
  mpaaProtectionLevel?: string;
  mpaaEstablishmentStage?: { slug?: string; name?: string };
  iucnCategory?: string;
  locations: string[];
  zoneId?: string;
  // The parcel's MPAtlas zones, listed when the click landed on none of them.
  zones?: { id: string; name?: string }[];
  isMarine: boolean;
};

export type MergeContext = {
  locale: string;
  getLocationName: ReturnType<typeof useLocationName>;
  isIhoActive: boolean; // TECH-3764: Clean up iho flag
  protectionLevelNames?: Record<string, string>;
  establishmentStageNames?: Record<string, string>;
};

const mergeParcelGroup = (id: string, group: Pa[], context: MergeContext): MergedPa => {
  const { locale, getLocationName, isIhoActive } = context;
  const baseRow = group.find((row) => row.data_source?.slug === 'protected-planet') ?? group[0];
  const zoneRow = group.find((row) => normalizeId(row.zone_id));

  const iucnCategory = group.find((row) => row.iucn_category)?.iucn_category;
  const mpaaProtectionLevel = group.find((row) => row.mpaa_protection_level)?.mpaa_protection_level;
  const mpaaEstablishmentStage = group.find(
    (row) => row.mpaa_establishment_stage
  )?.mpaa_establishment_stage;
  const protectionStatus = pickLocalized(baseRow.protection_status, locale);
  const establishmentStage = pickLocalized(mpaaEstablishmentStage, locale);

  const locationsByCode = new Map<string, string>();
  group.forEach((row) => {
    if (row.location?.type === 'sea' && !isIhoActive) return;
    const name = getLocationName(row.location);
    if (row.location?.code && name) locationsByCode.set(row.location.code, name);
  });

  return {
    id,
    wdpaid: normalizeId(group[0].wdpaid) ?? '',
    wdpaPId: normalizeParcelId(baseRow.wdpa_p_id),
    name: (zoneRow ?? baseRow).name,
    area: (zoneRow ?? baseRow).area,
    protectionStatus: protectionStatus && {
      slug: protectionStatus.slug,
      name: protectionStatus.name,
    },
    mpaaProtectionLevel: pickLocalized(mpaaProtectionLevel, locale)?.name,
    mpaaEstablishmentStage: establishmentStage && {
      slug: establishmentStage.slug,
      name: establishmentStage.name,
    },
    iucnCategory: pickLocalized(iucnCategory, locale)?.name,
    locations: [...locationsByCode.values()],
    zoneId: normalizeId(zoneRow?.zone_id),
    isMarine: baseRow.environment?.slug === 'marine',
  };
};

// An MPAtlas zone that is not yet established has no `/pas` row, so its card
// comes from the tile alone.
const unestablishedZoneCard = (clicked: ClickedPa, context: MergeContext): MergedPa => {
  const { getLocationName, protectionLevelNames, establishmentStageNames } = context;

  return {
    id: `zone-${clicked.zoneId}`,
    wdpaid: clicked.wdpaid ?? '',
    wdpaPId: clicked.wdpaPId,
    name: clicked.name,
    designation: clicked.designation,
    year: clicked.year,
    mpaaProtectionLevel:
      protectionLevelNames?.[clicked.protectionLevelSlug] ?? clicked.protectionLevelSlug,
    mpaaEstablishmentStage: clicked.establishmentStageSlug
      ? {
          slug: clicked.establishmentStageSlug,
          name:
            establishmentStageNames?.[clicked.establishmentStageSlug] ??
            clicked.establishmentStageSlug,
        }
      : undefined,
    locations: [
      ...new Set(
        readTileLocations(clicked.locationCode).map((location) => getLocationName(location))
      ),
    ].filter(Boolean),
    zoneId: clicked.zoneId,
    isMarine: true,
  };
};

// Sites without a zone id first, by WDPAID; then MPAtlas zones by zone id.
const byZoneThenWdpaid = (a: MergedPa, b: MergedPa) => {
  if (!a.zoneId !== !b.zoneId) return a.zoneId ? 1 : -1;
  if (a.zoneId) return a.zoneId.localeCompare(b.zoneId ?? '', undefined, { numeric: true });
  return (
    a.wdpaid.localeCompare(b.wdpaid, undefined, { numeric: true }) ||
    a.id.localeCompare(b.id, undefined, { numeric: true })
  );
};

export const mergeProtectedAreas = (
  rows: Pa[],
  clicked: ClickedPa[],
  context: MergeContext
): MergedPa[] => {
  const protectedPlanetParcelIds = new Set(
    rows
      .filter((row) => row.data_source?.slug === 'protected-planet')
      .map((row) => normalizeId(row.wdpa_p_id))
      .filter(Boolean)
  );
  const resolvedClicked = clicked.map((pa) => ({
    ...pa,
    wdpaPId: resolveParcelId(pa, protectedPlanetParcelIds),
  }));
  const rowPaKey = (row: Pa) => {
    const wdpaid = normalizeId(row.wdpaid);
    const wdpaPId = normalizeParcelId(row.wdpa_p_id);
    return paKeyOf({
      wdpaPId: resolveParcelId({ wdpaPId, wdpaid }, protectedPlanetParcelIds),
      wdpaid,
    });
  };

  const cards = [...clickedCards(resolvedClicked, cardKey).entries()].flatMap(([id, pa]) => {
    const paKey = paKeyOf(pa);
    const parcelRows = paKey ? rows.filter((row) => rowPaKey(row) === paKey) : [];
    const siteRows = parcelRows.filter((row) => !normalizeId(row.zone_id));

    if (pa.zoneId) {
      const zoneRows = rows.filter((row) => normalizeId(row.zone_id) === pa.zoneId);
      return zoneRows.length
        ? [mergeParcelGroup(id, [...zoneRows, ...siteRows], context)]
        : [unestablishedZoneCard(pa, context)];
    }

    const zones = new Map<string, string | undefined>();
    parcelRows.forEach((row) => {
      const zoneId = normalizeId(row.zone_id);
      if (zoneId) zones.set(zoneId, row.name);
    });

    if (zones.size <= 1)
      return parcelRows.length ? [mergeParcelGroup(id, parcelRows, context)] : [];
    if (!siteRows.length) return [];

    return [
      {
        ...mergeParcelGroup(id, siteRows, context),
        zones: [...zones.entries()]
          .map(([zoneId, name]) => ({ id: zoneId, name }))
          .sort((a, b) => (a.name ?? a.id).localeCompare(b.name ?? b.id)),
      },
    ];
  });

  return cards.sort(byZoneThenWdpaid);
};
