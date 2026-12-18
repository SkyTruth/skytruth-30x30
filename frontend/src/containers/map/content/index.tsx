import { useSyncMapContentSettings } from '@/containers/map/sync-settings';
import { FCWithMessages } from '@/types';

import Details from './details';
import Map from './map';

const MapContent: FCWithMessages = () => {
  const [{ showDetails }] = useSyncMapContentSettings();

  return (
    <>
      <div className="max-lg:relative max-lg:min-h-0 max-lg:flex-1">
        <Map />
      </div>
      {showDetails && (
        <div className="relative h-full w-full overflow-hidden border-b border-r border-black">
          <Details />
        </div>
      )}
    </>
  );
};

MapContent.messages = [...Map.messages, ...Details.messages];

export default MapContent;
