import type { ReactNode } from 'react';
import { Pixel } from './Pixel';
import './rooms.css';
import './study.css';
import './shelves.css';
import './workspace.css';

const rooms = {
  vocab: ['ticket', 'ことば'],
  review: ['blossom', '復習の時間'],
  reading: ['book', '読書の時間'],
  workbench: ['letter', '翻訳室'],
  packs: ['pack', '本棚'],
  admin: ['crown', '管理室'],
} as const;

interface HeadingProps {
  room: keyof typeof rooms;
  title: string;
  description: string;
  action?: ReactNode;
  children?: ReactNode;
}

export function RoomHeading({ room, title, description, action, children }: HeadingProps) {
  const [stamp, label] = rooms[room];
  return (
    <header className="room-heading">
      <div className="room-landscape" aria-hidden="true" />
      <div className="room-copy">
        <div className="room-mark" aria-hidden="true" lang="ja">
          <Pixel name={stamp} size={23} />
          {label}
        </div>
        <div className="room-title">
          <h1>{title}</h1>
          {action}
        </div>
        <p>{description}</p>
        {children}
      </div>
    </header>
  );
}
