import React, {memo} from 'react';

// Dordor Cup's own pixel art, drawn on small grids so every edge is a hard pixel.
const INK = {k: '#2A2630', y: '#F2E09C', d: '#CDB66B', w: '#FFFBEF', p: '#EEA5BD', q: '#C67C96', t: '#4F9E9B', g: '#2E6E6F', s: '#1D2B33'};
const CUP = [
  '..kkkkkkkkkkkk..',
  '.kkywwyyyyyydkk.',
  'kyykywyyyyydkddk',
  'kykkywyyyyydkkdk',
  'kykkywyyyyydkkdk',
  'kyykywyyyyydkddk',
  '.kkykwyyyyydkdk.',
  '..kkkywyyyydkk..',
  '....kywyyydk....',
  '.....kyyydk.....',
  '......kydk......',
  '......kydk......',
  '.....kpppqk.....',
  '....kpppppqk....',
  '...kkkkkkkkkk...',
];
const SET = [
  '....k........k....',
  '.....k......k.....',
  '......k....k......',
  '.......k..k.......',
  'kkkkkkkkkkkkkkkkkk',
  'kppppppppppppppppk',
  'kpkkkkkkkkkkkkkkpk',
  'kpksssssssssssskpk',
  'kpksssssssssssskpk',
  'kpksssssssssssskpk',
  'kpksssssssssssskpk',
  'kpksssssssssssskpk',
  'kpksssssssssssskpk',
  'kpksssssssssssskpk',
  'kpksssssssssssskpk',
  'kpkkkkkkkkkkkkkkpk',
  'kqqqqqqqqqqqykyqqk',
  'kkkkkkkkkkkkkkkkkk',
  '..kkk........kkk..',
];
function Pixels({rows, className}) {
  const paths = {};
  rows.forEach((row, y) => [...row].forEach((c, x) => { if (c !== '.') paths[c] = `${paths[c] || ''}M${x} ${y}h1v1h-1z`; }));
  return <svg viewBox={`0 0 ${rows[0].length} ${rows.length}`} className={className} shapeRendering="crispEdges" aria-hidden="true">
    {Object.entries(paths).map(([c, d]) => <path key={c} d={d} fill={INK[c]}/>)}
  </svg>;
}
export const Trophy = memo(({className = ''}) => <Pixels rows={CUP} className={`cup-trophy ${className}`}/>);
export const Television = memo(({letter, label, delay = 0}) => <span className="cup-tv" style={{'--on': `${delay}ms`}}>
  <span className="cup-tv-set"><Pixels rows={SET} className="cup-tv-art"/><b key={letter} className="cup-tv-letter">{letter}</b></span>
  <small>{label}</small>
</span>);

export const Confetti = memo(() => <div className="cup-confetti" aria-hidden="true">
  {Array.from({length: 36}, (_, i) => <i key={i} style={{'--x': `${(i * 37) % 100}%`, '--d': `${(i % 9) * 260}ms`, '--t': `${2600 + (i % 5) * 420}ms`,
    background: ['#EEA5BD', '#F2E09C', '#A3D6BD', '#C9BCE6', '#FFFFFF'][i % 5]}}/>)}
</div>);
