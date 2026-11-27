'use client';

import React, { useEffect, useRef, useState } from 'react';
import mermaid from 'mermaid';

interface MermaidChartProps {
  chart: string;
  className?: string;
}

export const MermaidChart: React.FC<MermaidChartProps> = ({ chart, className = '' }) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const [svgContent, setSvgContent] = useState<string>('');
  const [hasError, setHasError] = useState(false);

  useEffect(() => {
    mermaid.initialize({
      startOnLoad: false,
      theme: 'dark',
      securityLevel: 'strict',
      fontFamily: 'inherit',
      themeVariables: {
        darkMode: true,
        background: '#090d16',
        primaryColor: '#6366f1',
        primaryTextColor: '#f8fafc',
        primaryBorderColor: '#818cf8',
        lineColor: '#94a3b8',
        secondaryColor: '#3b82f6',
        tertiaryColor: '#1e293b'
      }
    });
  }, []);

  useEffect(() => {
    let isMounted = true;
    const renderChart = async () => {
      if (!chart.trim()) return;
      setHasError(false);
      const uniqueId = `mermaid-${Math.random().toString(36).substring(2, 9)}`;
      try {
        const { svg } = await mermaid.render(uniqueId, chart.trim());
        if (isMounted) {
          setSvgContent(svg);
        }
      } catch (err) {
        console.warn('Mermaid rendering error:', err);
        if (isMounted) {
          setHasError(true);
        }
      }
    };

    renderChart();
    return () => {
      isMounted = false;
    };
  }, [chart]);

  if (hasError) {
    return (
      <div className={`my-4 p-4 rounded-xl border border-amber-500/20 bg-amber-500/5 text-xs font-mono text-amber-300 overflow-x-auto ${className}`}>
        <div className="font-semibold mb-1">Diagram definition:</div>
        <pre className="whitespace-pre-wrap">{chart}</pre>
      </div>
    );
  }

  return (
    <figure
      ref={containerRef}
      className={`my-5 p-4 rounded-xl border border-slate-800 bg-slate-900/60 shadow-lg flex justify-center items-center overflow-x-auto ${className}`}
      dangerouslySetInnerHTML={{ __html: svgContent }}
      role="img"
      aria-label={`Diagram. Text definition: ${chart.replace(/\s+/g, ' ')}`}
    />
  );
};
