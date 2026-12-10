import { useCallback, useMemo, useState } from 'react';

import { Check, XCircle } from 'lucide-react';
import { useTranslations } from 'next-intl';

import {
  Command,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandEmpty,
} from '@/components/ui/command';
import useLocationName from '@/hooks/use-location-name';
import { cn } from '@/lib/classnames';
import { FCWithMessages } from '@/types';
import { Location } from '@/types/generated/strapi.schemas';

type LocationDropdownProps = {
  className?: HTMLDivElement['className'];
  searchPlaceholder?: string;
  filteredLocations: Location[];
  selectedLocation: Set<string>;
  isCustomRegionTab: boolean;
  onSelected: (code: string) => void;
  dividerIndex?: number;
};

enum LocationType {
  country = 'country',
  region = 'region',
  highseas = 'highseas',
  sea = 'sea',
  worldwide = 'worldwide',
}

const LocationDropdown: FCWithMessages<LocationDropdownProps> = ({
  className,
  searchPlaceholder = 'Search',
  filteredLocations,
  selectedLocation,
  isCustomRegionTab,
  onSelected,
  dividerIndex,
}) => {
  const t = useTranslations('containers.map-sidebar-main-panel');
  const getLocationName = useLocationName();

  const [searchTerm, setSearchTerm] = useState<string>('');

  const normalize = (s: string) => s.normalize?.('NFKD').toLowerCase() || s.toLowerCase();

  const resolveName = useCallback(
    (item: Location) => {
      return item?.code === 'clear' ? t('clear-all') : getLocationName(item);
    },
    [getLocationName, t]
  );

  const visibleLocations = useMemo(() => {
    if (!searchTerm) return filteredLocations;

    const query = normalize(searchTerm);
    return filteredLocations.filter((item) => {
      const name = resolveName(item);
      return normalize(name).includes(query);
    });
  }, [filteredLocations, searchTerm, resolveName]);

  // `dividerIndex` is based on unsearched locations, need to count how many selected
  // locations survive the search
  const visibleDividerIndex = useMemo(() => {
    if (dividerIndex === null) return null;

    const itemsAboveDivider = new Set(filteredLocations.slice(0, dividerIndex + 1));
    return visibleLocations.filter((item) => itemsAboveDivider.has(item)).length - 1;
  }, [dividerIndex, filteredLocations, visibleLocations]);

  return (
    <Command label={searchPlaceholder} className={cn(className)} shouldFilter={false}>
      <CommandInput
        value={searchTerm}
        onValueChange={setSearchTerm}
        placeholder={searchPlaceholder}
      />
      <CommandEmpty>{t('no-result')}</CommandEmpty>
      <CommandGroup className="mt-4 max-h-64 overflow-y-auto">
        {visibleLocations.map((item, idx) => {
          const { code, type } = item;
          const locationName = resolveName(item);

          const locationType = LocationType[type];
          const Selected = isCustomRegionTab ? XCircle : Check;

          if (!locationName) return null;

          return (
            <div key={code}>
              <CommandItem value={locationName} onSelect={() => onSelected(code)}>
                <div className="flex w-full cursor-pointer justify-between gap-x-4">
                  <div className="flex text-base font-bold">
                    {selectedLocation.has(code) && (
                      <Selected className="relative top-1 mr-1 inline-block h-4 w-4 flex-shrink-0" />
                    )}
                    {locationName}
                  </div>
                  <span className="flex flex-shrink-0 items-center font-mono text-xs capitalize text-gray-300">
                    {locationType ? t(locationType) : null}
                  </span>
                </div>
              </CommandItem>
              {idx === visibleDividerIndex ? <hr className="w-full" /> : null}
            </div>
          );
        })}
      </CommandGroup>
    </Command>
  );
};

LocationDropdown.messages = [
  'containers.map-sidebar-main-panel',
  // Required by the `useLocationName` hook
  'locations',
];

export default LocationDropdown;
