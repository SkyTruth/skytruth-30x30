import { useCallback, useEffect, useMemo, useState, useRef } from 'react';

import { useRouter } from 'next/router';

import { useSetAtom } from 'jotai';
import { useLocale, useTranslations } from 'next-intl';

import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { PAGES } from '@/constants/pages';
import { CUSTOM_REGION_CODE } from '@/containers/map/constants';
import {
  useMapSearchParams,
  useSyncCustomRegion,
} from '@/containers/map/content/map/sync-settings';
import { sharedMarineAreaCountriesAtom } from '@/containers/map/store';
import { useSyncMapContentSettings } from '@/containers/map/sync-settings';
import useCustomRegionType from '@/hooks/use-custom-region-type';
import useLocationName from '@/hooks/use-location-name';
import useMapDefaultLayers, { NO_LAYERS_TO_KEEP } from '@/hooks/use-map-default-layers';
import useMapLocationLayers, { BOUNDARY_LAYER_SLUGS } from '@/hooks/use-map-location-layers';
import useScrollPosition from '@/hooks/use-scroll-position';
import useMapLocationBounds from '@/hooks/useMapLocationBounds';
import { cn } from '@/lib/classnames';
import { FCWithMessages } from '@/types';
import { useGetLocations } from '@/types/generated/location';

import LocationSelector from '../../location-selector';

import CountriesList from './countries-list';
import DetailsButton from './details-button';
import Warning from './warning';
import EmptyRegionWidget from './widgets/empty-region-widget';
import MarineWidgets from './widgets/marine-widgets';
import SummaryWidgets from './widgets/summary-widgets';
import TerrestrialWidgets from './widgets/terrestrial-widgets';

const SidebarDetails: FCWithMessages = () => {
  const locale = useLocale();
  const t = useTranslations('containers.map-sidebar-main-panel');
  const getLocationName = useLocationName();

  const containerRef = useRef<HTMLDivElement | null>(null);
  const containerScroll = useScrollPosition(containerRef);

  const [isWarningCollapsed, setIsWarningCollapsed] = useState(false);

  const {
    push,
    query: { locationCode = 'GLOB' },
  } = useRouter();

  const [customRegionLocations] = useSyncCustomRegion();
  const { customRegionType } = useCustomRegionType();
  const searchParams = useMapSearchParams();
  const [{ tab }, setSettings] = useSyncMapContentSettings();

  const setSharedMarineAreasCountries = useSetAtom(sharedMarineAreaCountriesAtom);

  const isCustomRegion = locationCode === CUSTOM_REGION_CODE;
  const location =
    isCustomRegion && customRegionLocations
      ? [...[...customRegionLocations].map((loc) => loc.toUpperCase()), locationCode]
      : [locationCode];

  const { data: locationsData } = useGetLocations(
    {
      locale,
      // @ts-ignore
      fields: ['name', 'type', 'code', 'has_shared_marine_area'],
      filters: {
        code: {
          $in: location,
        },
      },
      // @ts-ignore
      ...(!isCustomRegion
        ? {
            populate: {
              members: {
                fields: ['code', 'type'],
              },
              groups: {
                fields: ['code', 'type'],
              },
            },
          }
        : {}),
    },
    {
      query: {
        placeholderData: { data: [] },
      },
    }
  );

  const mapLocationRelations = useCallback(
    (relation: string) => {
      const mappedLocs = locationsData?.data[0]?.[relation]?.map((item) => ({
        code: item?.code,
        name: getLocationName(item),
      }));
      return mappedLocs;
    },
    [locationsData?.data, getLocationName]
  );

  const titleCountry = useMemo(() => {
    if (isCustomRegion) {
      return locationsData?.data?.find((loc) => loc?.code === CUSTOM_REGION_CODE);
    }
    return locationsData?.data[0];
  }, [locationsData, isCustomRegion]);

  const [memberCountries, sharedMarineAreaCountries] = useMemo(() => {
    if (!isCustomRegion) {
      return [mapLocationRelations('members'), []];
    }
    const members = [];
    const hasSharedMarineArea = [];
    for (const country of locationsData?.data) {
      if (country.code !== CUSTOM_REGION_CODE) {
        const name = getLocationName(country);
        members.push({
          code: country.code,
          name,
        });
        if (country.has_shared_marine_area) {
          hasSharedMarineArea.push(name);
        }
      }
    }
    return [members, hasSharedMarineArea];
  }, [mapLocationRelations, isCustomRegion, getLocationName, locationsData]);

  setSharedMarineAreasCountries(sharedMarineAreaCountries);

  const sovereignCountries = useMemo(() => {
    if (isCustomRegion) {
      return [];
    }
    const groupCountries = mapLocationRelations('groups');
    return groupCountries?.filter((loc) => loc?.code[loc?.code?.length - 1] === '*');
  }, [mapLocationRelations, isCustomRegion]);

  const handleLocationSelected = useCallback(
    (locationCode) => {
      push(
        `${PAGES.progressTracker}/${locationCode}?${decodeURIComponent(searchParams.toString())}`
      );
    },
    [push, searchParams]
  );

  const handleTabChange = useCallback(
    (tab: string) => setSettings((prevSettings) => ({ ...prevSettings, tab })),
    [setSettings]
  );

  const handleToggleWarning = () => setIsWarningCollapsed(!isWarningCollapsed);

  // Scroll to the top when the tab changes (whether that's initiated by clicking on the tab trigger
  // or programmatically via `setSettings` in a different component) or when the location changes
  useEffect(() => {
    containerRef.current?.scrollTo({ top: 0 });
  }, [tab, locationCode]);

  const isSeas = isCustomRegion ? customRegionType === 'sea' : titleCountry?.type === 'sea';

  // Seas have no terrestrial counterpart layer, so keep the sea boundary on
  // if its turned on.
  useMapDefaultLayers(isSeas ? BOUNDARY_LAYER_SLUGS.sea.marine : NO_LAYERS_TO_KEEP);

  // Update the map's position based on the location
  useMapLocationBounds();

  // Show the location's boundaries on top of the map
  useMapLocationLayers(titleCountry);

  return (
    <Tabs value={tab} onValueChange={handleTabChange} className="flex h-full w-full flex-col">
      <div className="flex flex-shrink-0 flex-col gap-x-5 gap-y-2 border-b border-black bg-orange px-4 pt-4 md:px-8 md:pt-6">
        <h1
          className={cn({
            'text-ellipsis font-black transition-all': true,
            'min-h-[3rem] text-3xl lg:text-5xl': containerScroll === 0,
            'min-h-[1.75rem] text-xl': containerScroll > 0,
          })}
        >
          {getLocationName(titleCountry)}
        </h1>
        <LocationSelector
          theme="orange"
          isCustomRegionActive={isCustomRegion}
          sharedMarineAreaCountries={sharedMarineAreaCountries}
          onChange={handleLocationSelected}
          toggleWarning={handleToggleWarning}
        />
        {!isWarningCollapsed && isCustomRegion && sharedMarineAreaCountries.length > 1 ? (
          <Warning toggleWarning={handleToggleWarning} />
        ) : null}

        <CountriesList
          className="w-full shrink-0"
          bgColorClassName="bg-orange"
          countries={sovereignCountries}
          title={t('claimed-by')}
        />
        <CountriesList
          className="w-full shrink-0"
          bgColorClassName="bg-orange"
          countries={memberCountries}
          isCustomRegion={isCustomRegion}
          isSeas={isSeas}
        />
        <TabsList className="relative top-px mt-5 w-full flex-shrink-0">
          <TabsTrigger value="summary">{t('summary')}</TabsTrigger>
          <TabsTrigger value="terrestrial">{t('terrestrial')}</TabsTrigger>
          <TabsTrigger value="marine">{t('marine')}</TabsTrigger>
        </TabsList>
      </div>
      <div ref={containerRef} className="flex-grow overflow-y-auto">
        <TabsContent value="summary">
          {isCustomRegion && !customRegionLocations?.size ? (
            <EmptyRegionWidget />
          ) : (
            <SummaryWidgets />
          )}
        </TabsContent>
        <TabsContent value="terrestrial">
          {isCustomRegion && !customRegionLocations?.size ? (
            <EmptyRegionWidget />
          ) : (
            <TerrestrialWidgets />
          )}
        </TabsContent>
        <TabsContent value="marine">
          {isCustomRegion && !customRegionLocations?.size ? (
            <EmptyRegionWidget />
          ) : (
            <MarineWidgets />
          )}
        </TabsContent>
      </div>
      <div className="shrink-0 border-t border-t-black bg-white px-4 py-5 md:px-8">
        <DetailsButton
          disabled={isCustomRegion && !customRegionLocations?.size}
          locationType={titleCountry?.type}
        />
      </div>
    </Tabs>
  );
};

SidebarDetails.messages = [
  'containers.map-sidebar-main-panel',
  // Required by the `useLocationName` hook
  'locations',
  ...LocationSelector.messages,
  ...CountriesList.messages,
  ...DetailsButton.messages,
  ...SummaryWidgets.messages,
  ...MarineWidgets.messages,
  ...Warning.messages,
];

export default SidebarDetails;
