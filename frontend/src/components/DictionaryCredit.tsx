import type { DictionaryCredit as Credit } from '../lib/api';
import { attributionUrl } from '../lib/sceneMedia';

export function DictionaryCredit({ credit }: { credit: Credit }) {
  const source = attributionUrl(credit.url), license = attributionUrl(credit.license_url);
  return <p className="dictionary-credit muted small-copy">
    {source ? <a href={source} target="_blank" rel="noopener noreferrer">{credit.attribution}</a> : credit.attribution}
    {' · '}{license ? <a href={license} target="_blank" rel="noopener noreferrer">{credit.license}</a> : credit.license}
    {' · '}{credit.dataset}
  </p>;
}
