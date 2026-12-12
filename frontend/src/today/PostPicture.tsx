import { Stamp } from 'lucide-react';
import { scenery } from './scenery';

export function PostPicture({ day }: { day: string }) {
  const place = scenery(day);
  return (
    <span className="post-picture" aria-hidden="true">
      <span
        style={{
          backgroundImage: `url("${place.image}")`,
          backgroundSize: 'auto ' + place.rows * 102 + '%',
          backgroundPosition: '58% ' + (place.side ? '99%' : '1%'),
        }}
      />
      <span className="post-seal">
        <Stamp size={17} />
        <small>{day.slice(5).replace('-', '.')}</small>
      </span>
    </span>
  );
}
