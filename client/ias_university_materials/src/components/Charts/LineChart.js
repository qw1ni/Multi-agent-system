import React from 'react';
import { Line } from 'react-chartjs-2';
import { cssVar, useColorMode } from '../../styles/ColorMode';
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Title,
  Tooltip,
  Legend,
} from 'chart.js';

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, Title, Tooltip, Legend);

const LineChart = ({ chartData, title }) => {
  const { mode } = useColorMode();
  const ink = cssVar('--heading', '#111827');
  const muted = cssVar('--muted', '#4b5563');
  const line = cssVar('--line', '#e0e0e0');
  const options = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: {
        display: true,
        position: 'top',
        labels: { color: ink }
      },
      tooltip: {
        mode: 'index',
        intersect: false
      },
      datalabels: false,
      title: {
        display: Boolean(title),
        text: title,
        align: 'center',
        color: ink,
        font: {
          size: 18,
          weight: 'bold'
        },
        padding: {
          top: 10,
          bottom: 20
        }
      }
    },
    interaction: {
      mode: 'index',
      intersect: false
    },
    scales: {
      x: {
        ticks: { color: muted },
        grid: { color: line }
      },
      y: {
        beginAtZero: true,
        ticks: { color: muted },
        grid: { color: line }
      }
    }
  };


  return <Line key={mode} data={chartData} options={options} />;
};

export default LineChart;