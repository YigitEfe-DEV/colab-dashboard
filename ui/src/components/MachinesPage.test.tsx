import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { MachinesPage } from './MachinesPage';
import { translations } from '../i18n/translations';
import { resetMockMachines } from '../api/tauri';

// Runs against the mock backend in api/tauri.ts (no Tauri runtime in jsdom).
describe('MachinesPage', () => {
  beforeEach(() => resetMockMachines());

  it('lists dashboard, CLI and external machines with origin badges and live load', async () => {
    const t = translations.tr;
    render(<MachinesPage t={t} language="tr" />);

    const external = await screen.findByTestId('machine-gpu-t4-s-mock-browser');
    expect(within(external).getByText(t.machines.origin.external)).toBeInTheDocument();
    expect(within(external).getByText(t.machines.unnamed)).toBeInTheDocument();
    expect(within(screen.getByTestId('machine-gpu-l4-s-mock-cli')).getByText('ball2')).toBeInTheDocument();
    expect(
      within(screen.getByTestId('machine-gpu-a100-s-mock-dashboard')).getByText(t.services.qwen_vl.title)
    ).toBeInTheDocument();

    // Live load meters appear after the first probe.
    await waitFor(() => expect(within(external).getAllByRole('meter').length).toBe(5), { timeout: 3000 });
    expect(within(external).getByText(/NVIDIA T4/)).toBeInTheDocument();
  });

  it('renders credit tiles and both charts, and switches range', async () => {
    const t = translations.en;
    const user = userEvent.setup();
    render(<MachinesPage t={t} language="en" />);

    expect(await screen.findByRole('img', { name: t.machines.balanceChart })).toBeInTheDocument();
    expect(screen.getByRole('img', { name: t.machines.spendChart })).toBeInTheDocument();
    expect(screen.getByText(t.machines.spentInRange)).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: t.machines.range['7d'] }));
    expect(screen.getByRole('tab', { name: t.machines.range['7d'] })).toHaveAttribute('aria-selected', 'true');

    await user.click(screen.getByRole('button', { name: t.machines.showTable }));
    expect(await screen.findByRole('table')).toBeInTheDocument();
  });

  it('asks for confirmation (with an external warning) before stopping a machine', async () => {
    const t = translations.en;
    const user = userEvent.setup();
    const onToast = vi.fn();
    render(<MachinesPage t={t} language="en" onToast={onToast} />);

    const external = await screen.findByTestId('machine-gpu-t4-s-mock-browser');
    await user.click(within(external).getByRole('button', { name: t.machines.stop }));

    const dialog = screen.getByRole('dialog', { name: t.machines.confirmTitle });
    expect(within(dialog).getByText(t.machines.confirmExternal)).toBeInTheDocument();

    await user.click(within(dialog).getByRole('button', { name: t.machines.confirmYes }));
    await waitFor(() =>
      expect(screen.queryByTestId('machine-gpu-t4-s-mock-browser')).not.toBeInTheDocument()
    );
    expect(onToast).toHaveBeenCalled();
  });

  it('shows skeletons while loading, then a measuring state before the first load sample', async () => {
    const t = translations.tr;
    render(<MachinesPage t={t} language="tr" />);

    // Before the list arrives: skeleton cards + credit skeleton, no empty-state text.
    expect(screen.getByRole('status', { name: t.machines.updating })).toBeInTheDocument();
    expect(screen.queryByText(t.machines.empty)).not.toBeInTheDocument();
    expect(screen.queryByText(t.machines.noHistory)).not.toBeInTheDocument();

    // List arrived, probe still running: per-card measuring caption with hint.
    const card = await screen.findByTestId('machine-gpu-l4-s-mock-cli');
    expect(within(card).getByText(t.machines.loadFirstHint)).toBeInTheDocument();
    expect(card).toHaveAttribute('aria-busy', 'true');

    // Probe finished: real meters replace the placeholders.
    await waitFor(() => expect(within(card).getAllByRole('meter').length).toBe(5), { timeout: 3000 });
    expect(within(card).queryByText(t.machines.loadFirstHint)).not.toBeInTheDocument();
  });

  it('explains that live load is off instead of showing a spinner', async () => {
    const t = translations.en;
    const user = userEvent.setup();
    render(<MachinesPage t={t} language="en" />);
    await screen.findByTestId('machine-gpu-l4-s-mock-cli');
    await user.click(screen.getByRole('checkbox'));
    // Cards without a reading show the explanatory note.
    await waitFor(() => expect(screen.getAllByText(t.machines.loadOff).length).toBeGreaterThan(0));
  });
});
