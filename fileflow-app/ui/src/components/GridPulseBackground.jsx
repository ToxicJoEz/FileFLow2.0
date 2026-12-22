import React, { useEffect, useRef, useState } from 'react';

const CELL_SIZE = 40;

export default function GridPulseBackground({ animated }) {
  const container = useRef(null);
  const [cells, setCells] = useState([]);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => {
      const columns = Math.ceil(entry.contentRect.width / CELL_SIZE);
      const rows = Math.ceil(entry.contentRect.height / CELL_SIZE);
      const total = columns * rows;
      const selected = new Set();
      const count = Math.min(48, Math.ceil(total / 45));
      while (selected.size < count) selected.add(Math.floor(Math.random() * total));
      setCells([...selected].map((index) => ({
        x: (index % columns) * CELL_SIZE,
        y: Math.floor(index / columns) * CELL_SIZE,
        duration: 4 + Math.random() * 6,
        delay: -Math.random() * 10,
      })));
    });
    observer.observe(container.current);
    return () => observer.disconnect();
  }, []);

  return <div ref={container} aria-hidden="true" className={`grid-pulses${animated ? '' : ' grid-pulses--paused'}`}>
    {cells.map((cell, index) => <span key={index} style={{
      left: cell.x, top: cell.y,
      animationDuration: `${cell.duration}s`, animationDelay: `${cell.delay}s`,
    }} />)}
  </div>;
}
