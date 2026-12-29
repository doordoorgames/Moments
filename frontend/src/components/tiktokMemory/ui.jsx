import React from 'react';
import {Check, X} from 'lucide-react';
import Sketch from './Sketch';

// The pieces both games in this room share: TikTok Memory and I Draw, You Guess.
export const buzz = () => { try { navigator.vibrate?.(8); } catch { /* not supported */ } };

// Console-style 3D button: ink outline, a coloured lip underneath, gloss on top.
// Pressing sinks the face into the lip; letting go springs it back.
export function Btn({kind = 'primary', className = '', type = 'button', children, onPointerDown, ...rest}) {
  return <button type={type} className={`tm-btn tm-3d tm-btn-${kind} ${className}`} onPointerDown={e => { buzz(); onPointerDown?.(e); }} {...rest}>
    <span className="tm-btn-face tm-3d-face"><span className="tm-btn-label">{children}</span></span>
  </button>;
}

export function Card({className = '', children}) {
  return <div className={`tm-card-wrap ${className}`}><div className="tm-card">{children}</div></div>;
}

export const Kicker = ({children}) => <span className="tm-kicker"><span>{children}</span></span>;

export function Grid({game, marks, words, cursor, live, onPick}) {
  return <div className="tm-grid-wrap">
    <div className="tm-grid" style={{'--cols': game.cols, '--rows': game.rows}}>
      {Array.from({length: game.length}, (_, i) => {
        const d = game.drawings?.[i], m = marks?.[i], w = words?.[i];
        const cls = ['tm-cell', m === true && 'is-right', m === false && 'is-wrong', cursor === i && 'is-cursor', live === i && 'is-live', d == null && 'is-empty'].filter(Boolean).join(' ');
        return <button type="button" key={i} className={cls} disabled={!onPick} onClick={onPick ? () => onPick(i) : undefined}>
          <span className="tm-cell-n">{i + 1}</span>
          {d != null && <Sketch strokes={d}/>}
          {m != null && <span className="tm-cell-stamp">{m ? <Check size={18} strokeWidth={3.5}/> : <X size={18} strokeWidth={3.5}/>}</span>}
          {w && <span className="tm-cell-word">{w}</span>}
        </button>;
      })}
    </div>
  </div>;
}
