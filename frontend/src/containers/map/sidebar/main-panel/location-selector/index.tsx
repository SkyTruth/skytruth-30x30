import { useCallback, useMemo, useRef, useState } from 'react';

import { useRouter } from 'next/router';

import { useSetAtom } from 'jotai';
import { AlertTriangle, PlusCircle } from 'lucide-react';
import { useLocale, useTranslations } from 'next-intl';

import { CustomRegionActions, customRegionEngaged } from '@/components/analytics/heap';
import { Button } from '@/components/ui/button';
import Icon from '@/components/ui/icon';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { CUSTOM_REGION_CODE, isExcludedFromCustomRegion } from '@/containers/map/constants';
import { useSyncCustomRegion } from '@/containers/map/content/map/sync-settings';
import { popupAtom } from '@/containers/map/store';
import useCustomRegionType, { getCustomRegionType } from '@/hooks/use-custom-region-type';
import { useFeatureFlag } from '@/hooks/use-feature-flag';
import useLocationName from '@/hooks/use-location-name';
import { cn } from '@/lib/classnames';
import GlobeIcon from '@/styles/icons/globe.svg';
import MagnifyingGlassIcon from '@/styles/icons/magnifying-glass.svg';
import { FCWithMessages } from '@/types';
import { useGetLocations } from '@/types/generated/location';
import { LocationGroupsItem, Location } from '@/types/generated/strapi.schemas';

import LocationDropdown from './location-dropdown';
import LocationTypeToggle from './type-toggle';

export const FILTERS = {
  all: ['country', 'highseas', 'region', 'sea', 'worldwide'],
  country: ['country'],
  regionsHighseas: ['region', 'highseas', 'sea'],
  customRegion: ['country', 'highseas', 'sea'],
};

const BUTTON_CLASSES =
  'font-mono text-xs font-semibold no-underline normal-case ring-offset-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-black focus-visible:ring-offset-2 transition-all px-0 text-left h-auto justify-start py-0';

type LocationSelectorProps = {
  className?: HTMLDivElement['className'];
  theme: 'orange' | 'blue';
  isCustomRegionActive: boolean;
  sharedMarineAreaCountries: {
    code: string;
    name: string;
  }[];
  onChange: (locationCode: string) => void;
  toggleWarning: () => void;
};

const LocationSelector: FCWithMessages<LocationSelectorProps> = ({
  className = '',
  theme,
  isCustomRegionActive,
  sharedMarineAreaCountries,
  onChange,
  toggleWarning,
}) => {
  const t = useTranslations('containers.map-sidebar-main-panel');
  const locale = useLocale();
  const getLocationName = useLocationName();
  // TECH-3764: Clean up
  const isIhoActive = useFeatureFlag('is_iho_active');

  const {
    query: { locationCode = 'GLOB' },
  } = useRouter();

  const setPopup = useSetAtom(popupAtom);

  const [locationsFilter, setLocationsFilter] = useState<keyof typeof FILTERS>('all');
  const [locationPopoverOpen, setLocationPopoverOpen] = useState(false);

  const currentLocation = Array.isArray(locationCode) ? locationCode[0] : locationCode;
  const prevLocation = useRef(currentLocation !== CUSTOM_REGION_CODE ? currentLocation : 'GLOB');

  const [customRegionLocations, setCustomRegionLocations] = useSyncCustomRegion();
  const { customRegionType, canAddToCustomRegion } = useCustomRegionType();

  const { data: locationsData } = useGetLocations(
    {
      locale,
      'pagination[limit]': 1000,
    },
    {
      query: {
        placeholderData: { data: [] },
        select: ({ data }) => data,
      },
    }
  );

  const sortedLocations = useMemo(
    () =>
      [...locationsData].sort((a, b) =>
        getLocationName(a).localeCompare(getLocationName(b), locale)
      ),
    [locationsData, getLocationName, locale]
  );

  const filtersSearchLabels = useMemo(
    () => ({
      all: t('search-country-region'),
      country: t('search-country'),
      // TECH-3764: Clean up
      regionsHighseas: isIhoActive ? t('search-region-sea') : t('search-region-high-seas'),
      // TECH-3764: Clean up
      customRegion:
        customRegionType === 'sea'
          ? t('search-sea')
          : customRegionType === null && isIhoActive
            ? t('search-country-sea')
            : t('search-country'),
    }),
    [t, isIhoActive, customRegionType]
  );

  const handleLocationsFilterChange = (value) => {
    setLocationsFilter(value);
  };

  const handleLocationSelected = useCallback(
    async (locationCode: LocationGroupsItem['code']) => {
      if (!isCustomRegionActive) setLocationPopoverOpen(false);
      setPopup({});
      onChange(locationCode.toUpperCase());
    },
    [setPopup, onChange, isCustomRegionActive]
  );

  const handleCustomRegionUpdated = useCallback(
    (code: string) => {
      if (code === 'clear') {
        setCustomRegionLocations(new Set());
        customRegionEngaged({
          action: CustomRegionActions.Clear,
          region_type: customRegionType ?? undefined,
        });
      } else {
        const newLocs = new Set(customRegionLocations);
        let action: CustomRegionActions;
        if (customRegionLocations && customRegionLocations.has(code)) {
          newLocs.delete(code);
          action = CustomRegionActions.Remove;
        } else {
          newLocs.add(code);
          action = CustomRegionActions.Add;
        }
        setCustomRegionLocations(newLocs);
        const locationType = locationsData.find((location) => location.code === code)?.type;
        customRegionEngaged({
          action,
          country: code,
          custom_region: [...newLocs],
          region_type: getCustomRegionType(locationType),
        });
      }
    },
    [customRegionLocations, setCustomRegionLocations, customRegionType, locationsData]
  );

  const handleToggleCustomRegion = useCallback(() => {
    if (!isCustomRegionActive) {
      if (currentLocation !== CUSTOM_REGION_CODE) {
        prevLocation.current = currentLocation;
      }
      handleLocationSelected(CUSTOM_REGION_CODE);
      customRegionEngaged({
        action: customRegionLocations?.size ? CustomRegionActions.View : CustomRegionActions.Create,
        custom_region: customRegionLocations?.size ? [...customRegionLocations] : [],
        region_type: customRegionType ?? undefined,
      });
    } else {
      if (locationsFilter === 'customRegion') {
        setLocationsFilter('all');
      }
      handleLocationSelected(prevLocation.current);
      customRegionEngaged({
        action: CustomRegionActions.Close,
        custom_region: customRegionLocations?.size ? [...customRegionLocations] : [],
        region_type: customRegionType ?? undefined,
      });
    }
  }, [
    currentLocation,
    customRegionLocations,
    customRegionType,
    handleLocationSelected,
    isCustomRegionActive,
    locationsFilter,
    prevLocation,
  ]);

  const reorderedLocations = useMemo(() => {
    const globalLocation = sortedLocations.find((item) => item.type === 'worldwide');
    return [
      globalLocation,
      ...sortedLocations.filter(({ documentId }) => documentId !== globalLocation?.documentId),
    ].filter(Boolean);
  }, [sortedLocations]);

  const filteredLocations = useMemo(() => {
    if (!locationsFilter) {
      return reorderedLocations;
    }

    if (currentLocation !== CUSTOM_REGION_CODE && locationsFilter === 'customRegion') {
      setLocationsFilter('all');
    }

    // TECH-3764: Clean up
    let filtered = reorderedLocations.filter(
      (item) => FILTERS[locationsFilter].includes(item.type) && (isIhoActive || item.type !== 'sea')
    );

    if (locationsFilter === 'customRegion') {
      filtered = filtered.filter(({ code }) => !isExcludedFromCustomRegion(code));
      if (!customRegionLocations?.size) return filtered;

      // Bit of a hack to add the "clear all" button to the custom regions list.
      // LocationDropdown special-cases `code === 'clear'` to render `t('clear-all')`.
      const clearAll = { code: 'clear' } as Location;

      const top = [clearAll];
      const bottom = [];
      for (const location of filtered) {
        const { code, type } = location;

        if (customRegionLocations.has(code)) {
          top.push(location);
        } else if (canAddToCustomRegion(type)) {
          bottom.push(location);
        }
        filtered = [...top, ...bottom];
      }
    }
    return filtered;
  }, [
    currentLocation,
    locationsFilter,
    reorderedLocations,
    customRegionLocations,
    canAddToCustomRegion,
    isIhoActive,
  ]);

  const customRegionCTA = isCustomRegionActive
    ? t('close-custom-region')
    : customRegionLocations?.size
      ? t('view-custom-region')
      : t('create-custom-region');

  const showEEZWarning = isCustomRegionActive && sharedMarineAreaCountries.length > 1;

  return (
    <div
      className={cn('flex gap-2 gap-y-2', className, 'grid grid-cols-3 grid-cols-[auto_auto_1fr]')}
    >
      <Popover open={locationPopoverOpen} onOpenChange={setLocationPopoverOpen}>
        <PopoverTrigger asChild>
          <Button
            className={cn({ [BUTTON_CLASSES]: true, 'col-span-3': isCustomRegionActive })}
            type="button"
            variant="text-link"
          >
            <Icon icon={MagnifyingGlassIcon} className="mr-2 h-4 w-4 pb-px" />
            {isCustomRegionActive ? t('change-or-edit-location') : t('change-location')}
          </Button>
        </PopoverTrigger>
        <PopoverContent className="max-w-[26rem]" align="start">
          <LocationTypeToggle
            theme={theme}
            defaultValue={locationsFilter}
            value={locationsFilter}
            className="mb-4"
            onChange={handleLocationsFilterChange}
            isCustomRegionActive={isCustomRegionActive}
          />
          <LocationDropdown
            searchPlaceholder={filtersSearchLabels[locationsFilter]}
            filteredLocations={filteredLocations}
            selectedLocation={
              locationsFilter === 'customRegion'
                ? (customRegionLocations ?? new Set())
                : new Set([currentLocation])
            }
            isCustomRegionTab={locationsFilter === 'customRegion'}
            onSelected={
              locationsFilter === 'customRegion'
                ? handleCustomRegionUpdated
                : handleLocationSelected
            }
            dividerIndex={
              locationsFilter === 'customRegion' && customRegionLocations?.size
                ? customRegionLocations.size
                : null
            }
          />
        </PopoverContent>
      </Popover>
      {locationCode !== 'GLOB' && (
        <Button
          className={cn({ [BUTTON_CLASSES]: true, 'col-start-1': isCustomRegionActive })}
          type="button"
          variant="text-link"
          onClick={() => handleLocationSelected('GLOB')}
        >
          <Icon icon={GlobeIcon} className="mr-2 h-4 w-4 pb-px" />
          {t('global-view')}
        </Button>
      )}

      <Button
        className={cn({
          [BUTTON_CLASSES]: true,
          'row-start-2':
            (locationCode !== 'GLOB' && !isCustomRegionActive) ||
            (locale !== 'en' && !isCustomRegionActive),
        })}
        type="button"
        variant="text-link"
        onClick={handleToggleCustomRegion}
      >
        <PlusCircle
          className={cn(
            {
              'rotate-45': isCustomRegionActive,
            },
            'ease-&lsqb;cubic-bezier(0.87,_0,_0.13,_1)&rsqb; mr-2 h-4 w-4 pb-px transition-transform duration-300'
          )}
        />
        {customRegionCTA}
      </Button>

      {showEEZWarning ? (
        <Button
          className={cn({ [BUTTON_CLASSES]: true })}
          type="button"
          variant="text-link"
          onClick={toggleWarning}
          aria-label={t('warning')}
        >
          <AlertTriangle className="mr-2 max-h-4 w-auto min-w-4 pb-px" />
        </Button>
      ) : null}
    </div>
  );
};

LocationSelector.messages = [
  'containers.map-sidebar-main-panel',
  // Required by the `useLocationName` hook
  'locations',
  ...LocationTypeToggle.messages,
  ...LocationDropdown.messages,
];

export default LocationSelector;
