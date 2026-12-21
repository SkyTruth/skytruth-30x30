import { IconProps } from '@/components/ui/icon';
import type { CustomRegionType } from '@/hooks/use-custom-region-type';
import Mountain from '@/styles/icons/mountain.svg';
import Wave from '@/styles/icons/wave.svg';

export const EEZ_SOURCE = 'eez-countries-source';
export const FISHING_PROTECTION_SOURCE = 'protected-seas';
export const IHO_SOURCE = 'iho-seas-source';

export const BOUNDARY_POPUP_PROPERTIES_BY_SOURCE = {
  [EEZ_SOURCE]: {
    ids: ['ISO_TER1', 'ISO_TER2', 'ISO_TER3', 'ISO_SOV1', 'ISO_SOV2', 'ISO_SOV3'],
    // EEZ joint zones need a per-locale tile property to render their name —
    // other sources resolve names via `useLocationName` from their code/type.
    name: {
      en: 'name',
      es: 'name_es',
      fr: 'name_fr',
      pt: 'name_pt',
      id: 'name_id',
      sw: 'name_sw',
    },
  },
  'marine-regions-source': {
    ids: ['region_id'],
    locationType: 'region',
  },
  countries: {
    // There's currently only sov1 and sov2 but the code allows for sov3
    ids: ['location', 'ISO_SOV1', 'ISO_SOV2', 'ISO_SOV3'],
    locationType: 'country',
  },
  'terrestrial-regions': {
    ids: ['region_id'],
    locationType: 'region',
  },
  [IHO_SOURCE]: {
    ids: ['location'],
    locationType: 'sea',
  },
};

export const POPUP_ICON_BY_SOURCE = {
  [EEZ_SOURCE]: Wave as IconProps['icon'],
  [IHO_SOURCE]: Wave as IconProps['icon'],
  'marine-regions-source': Wave as IconProps['icon'],
  countries: Mountain as IconProps['icon'],
  'terrestrial-regions': Mountain as IconProps['icon'],
};

export const POPUP_BUTTON_CONTENT_BY_SOURCE = {
  [EEZ_SOURCE]: 'open-country-insights',
  [IHO_SOURCE]: 'open-body-of-water-insights',
  'marine-regions-source': 'open-region-insights',
  countries: 'open-country-insights',
  'terrestrial-regions': 'open-region-insights',
};

export const CUSTOM_REGION_TYPE_BY_SOURCE: Record<string, CustomRegionType> = {
  countries: 'country',
  [EEZ_SOURCE]: 'country',
  [IHO_SOURCE]: 'sea',
};
