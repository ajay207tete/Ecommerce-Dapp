import { useCallback, useEffect, useRef, useState } from 'react';
import { useTonConnectUI, useTonWallet, useIsConnectionRestored } from '@tonconnect/ui-react';
import OmnistonWidgetLoader from '@ston-fi/omniston-widget-loader';
import { Tonstakers } from 'tonstakers-sdk';
import { toast } from 'sonner';
import { ArrowLeftRight, Landmark, AlertTriangle } from 'lucide-react';

// Optional: take a small fee on swaps made through your site.
// Leave the address empty for no fee. 50 means 0.5% (allowed range 0 to 100).
const REFERRER_ADDRESS = '';
const REFERRER_FEE_BPS = 50;

// Your Tonstakers partner code (a number), once Tonstakers gives you one.
// 0 means no code, and then no referral notice is shown.
const TONSTAKERS_PARTNER_CODE = 0;

const css = `
#thruster-swap{
  --accent-9:#fcee0a;--accent-10:#e6d800;--accent-11:#fcee0a;
  --button-primary-text-color:#000;--button-primary-text-hover-color:#000;--button-primary-text-disabled-color:#000;
  --background-color:#0d0d0d;--border-radius:0px;--widget-width:480px;--widget-padding:16px;
}
`;

const fromNanoNum = (n) => Number(n || 0) / 1e9;
const toNanoBig = (s) => BigInt(Math.round(parseFloat(s) * 1e9));

function SwapWidget() {
  const ref = useRef(null);
  const [tonConnectUI] = useTonConnectUI();
  const [error, setError] = useState('');

  useEffect(() => {
    let widget = null;
    let cancelled = false;

    (async () => {
      try {
        const OmnistonWidget = await OmnistonWidgetLoader.load();
        if (cancelled || !ref.current) return;
        widget = new OmnistonWidget({
          // share the wallet connection your site already has
          tonconnect: { type: 'integrated', instance: tonConnectUI },
          widget: REFERRER_ADDRESS
            ? { referrerAddress: REFERRER_ADDRESS, referrerFeeBps: REFERRER_FEE_BPS }
            : {},
        });
        widget.mount(ref.current);
      } catch (e) {
        console.error(e);
        if (!cancelled) setError('Could not load the swap. Please try again later.');
      }
    })();

    return () => {
      cancelled = true;
      if (widget) widget.unmount();
    };
  }, [tonConnectUI]);

  return (
    <div>
      {error && (
        <div className="mb-4 border-l-2 border-[#ff003c] bg-[#ff003c]/10 p-3 text-sm text-white/80">{error}</div>
      )}
      <div ref={ref} id="thruster-swap" className="dark mx-auto" />
      <p className="mt-4 text-xs text-white/50 text-center max-w-md mx-auto">
        Swaps run through STON.fi and are signed in your own wallet. THRUSTER never holds your funds.
        {REFERRER_ADDRESS ? ` A ${(REFERRER_FEE_BPS / 100).toFixed(2)}% fee is added to swaps made here.` : ''}
      </p>
    </div>
  );
}

const EMPTY = { apy: null, available: 0, staked: 0, rate: null, withdrawals: [] };

function StakePanel() {
  const [tonConnectUI] = useTonConnectUI();
  const wallet = useTonWallet(); // the wallet connected to THRUSTER
  const restored = useIsConnectionRestored(); // true once TonConnect has finished restoring the saved wallet
  const tsRef = useRef(null);
  const [ready, setReady] = useState(false);
  const [slow, setSlow] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [err, setErr] = useState('');
  const [mode, setMode] = useState('stake'); // 'stake' or 'unstake'
  const [kind, setKind] = useState('standard'); // 'standard', 'instant' or 'best'
  const [amount, setAmount] = useState('');
  const [busy, setBusy] = useState(false);
  const [info, setInfo] = useState(EMPTY);

  const refresh = useCallback(async () => {
    const ts = tsRef.current;
    if (!ts) return;
    try {
      const [available, staked, apy, rates, withdrawals] = await Promise.all([
        ts.getAvailableBalance(),
        ts.getStakedBalance(),
        ts.getCurrentApy(),
        ts.getRates(),
        ts.getActiveWithdrawalNFTs(),
      ]);
      setInfo({
        available,
        staked,
        apy,
        rate: rates ? rates.tsTONTON : null,
        withdrawals: withdrawals || [],
      });
    } catch (e) {
      console.error(e);
    }
  }, []);

  useEffect(() => {
    // wait until TonConnect has finished restoring the saved wallet
    if (!restored) return undefined;

    setReady(false);
    setSlow(false);

    let ts;
    try {
      // The Tonstakers SDK only learns about a wallet from connection events.
      // If the wallet connected before this panel opened, no event would ever arrive,
      // so we replay the current wallet to the SDK as soon as it subscribes.
      const connector = new Proxy(tonConnectUI, {
        get(target, prop) {
          if (prop === 'onStatusChange') {
            return (callback, ...rest) => {
              if (target.wallet) {
                try {
                  callback(target.wallet);
                } catch (e) {
                  console.error(e);
                }
              }
              return target.onStatusChange(callback, ...rest);
            };
          }
          const value = target[prop];
          return typeof value === 'function' ? value.bind(target) : value;
        },
      });

      ts = new Tonstakers({
        connector,
        ...(TONSTAKERS_PARTNER_CODE ? { partnerCode: TONSTAKERS_PARTNER_CODE } : {}),
      });
    } catch (e) {
      console.error(e);
      setErr('Staking is not available right now.');
      return undefined;
    }
    tsRef.current = ts;

    const onInit = () => {
      setReady(true);
      setSlow(false);
      refresh();
    };
    const onDeinit = () => {
      setReady(false);
      setInfo(EMPTY);
    };

    ts.addEventListener('initialized', onInit);
    ts.addEventListener('deinitialized', onDeinit);
    if (ts.ready) onInit();

    const timer = setTimeout(() => setSlow(true), 12000);

    return () => {
      clearTimeout(timer);
      if (ts.removeEventListener) {
        ts.removeEventListener('initialized', onInit);
        ts.removeEventListener('deinitialized', onDeinit);
      }
    };
  }, [tonConnectUI, restored, attempt, refresh]);

  const limit = mode === 'stake' ? fromNanoNum(info.available) : fromNanoNum(info.staked);

  const submit = async () => {
    const ts = tsRef.current;
    const value = parseFloat(amount);
    if (!ts || !ready) {
      toast.error('Staking is still loading. Please wait a moment.');
      return;
    }
    if (!(value > 0)) {
      toast.error('Enter an amount');
      return;
    }
    if (value > limit) {
      toast.error(`The most you can use is ${limit.toFixed(4)}`);
      return;
    }

    setBusy(true);
    try {
      const nano = toNanoBig(amount);
      if (mode === 'stake') await ts.stake(nano);
      else if (kind === 'instant') await ts.unstakeInstant(nano);
      else if (kind === 'best') await ts.unstakeBestRate(nano);
      else await ts.unstake(nano);
      toast.success('Sent. Confirm it in your wallet. Your balance will update in about a minute.');
      setAmount('');
      setTimeout(refresh, 20000);
    } catch (e) {
      console.error(e);
      toast.error('The transaction was cancelled or failed.');
    } finally {
      setBusy(false);
    }
  };

  const tile = (on) =>
    `cut text-left p-3 border-l-4 transition-colors ${
      on ? 'border-[#fcee0a] bg-[#fcee0a]/10' : 'border-white/10 bg-[#0d0d0d] hover:border-[#00f0ff]'
    }`;
  const tabBtn = (on) =>
    `px-4 py-2 font-bold uppercase tracking-[0.14em] text-sm border-b-2 ${
      on ? 'border-[#fcee0a] text-[#fcee0a]' : 'border-transparent text-white/60 hover:text-white'
    }`;

  if (err) {
    return <div className="border-l-2 border-[#ff003c] bg-[#ff003c]/10 p-4 text-white/80">{err}</div>;
  }

  return (
    <div className="space-y-6">
      <div className="cut bg-[#0d0d0d] border-l-[3px] border-[#fcee0a] p-6">
        <h3 className="text-2xl mb-1">Stake TON with Tonstakers</h3>
        <p className="text-white/60 text-sm mb-5">
          You stake from your own wallet and receive tsTON, Tonstakers&apos; staking token. THRUSTER never holds your
          funds.
        </p>

        <div className="grid grid-cols-3 gap-[2px] bg-[#262626] mb-5">
          <div className="bg-black p-3">
            <div className="text-xs font-mono text-white/50">APY (varies)</div>
            <div className="text-xl font-bold text-[#fcee0a]">
              {info.apy != null ? `${Number(info.apy).toFixed(2)}%` : '...'}
            </div>
          </div>
          <div className="bg-black p-3">
            <div className="text-xs font-mono text-white/50">Your stake</div>
            <div className="text-xl font-bold text-white">{fromNanoNum(info.staked).toFixed(3)}</div>
            <div className="text-[11px] font-mono text-white/40">tsTON</div>
          </div>
          <div className="bg-black p-3">
            <div className="text-xs font-mono text-white/50">Available</div>
            <div className="text-xl font-bold text-white">{fromNanoNum(info.available).toFixed(3)}</div>
            <div className="text-[11px] font-mono text-white/40">TON</div>
          </div>
        </div>

        {!restored ? (
          <div className="text-white/60 text-sm">Checking your wallet...</div>
        ) : !wallet ? (
          <button type="button" className="cp-btn w-full text-center" onClick={() => tonConnectUI.openModal()}>
            Connect wallet to stake
          </button>
        ) : !ready ? (
          <div className="border-l-2 border-[#00f0ff] bg-[#00f0ff]/5 p-4">
            <div className="text-white/80 text-sm font-mono">Loading your staking info...</div>
            {slow && (
              <div className="mt-3">
                <p className="text-white/60 text-sm mb-3">
                  This is taking longer than usual. Your wallet is connected, so you can try again.
                </p>
                <button
                  type="button"
                  className="cp-btn cp-btn-outline !py-2 !px-4 text-sm"
                  onClick={() => setAttempt((a) => a + 1)}
                >
                  Retry
                </button>
              </div>
            )}
          </div>
        ) : (
          <div>
            <div role="tablist" className="flex border-b border-[#262626] mb-4">
              <button type="button" role="tab" aria-selected={mode === 'stake'} className={tabBtn(mode === 'stake')} onClick={() => { setMode('stake'); setAmount(''); }}>
                Stake
              </button>
              <button type="button" role="tab" aria-selected={mode === 'unstake'} className={tabBtn(mode === 'unstake')} onClick={() => { setMode('unstake'); setAmount(''); }}>
                Unstake
              </button>
            </div>

            <label htmlFor="stake-amount" className="block mb-2 text-sm uppercase tracking-wider text-white/70">
              Amount ({mode === 'stake' ? 'TON' : 'tsTON'})
            </label>
            <div className="flex gap-2 mb-4">
              <input
                id="stake-amount"
                type="number"
                inputMode="decimal"
                min="0"
                step="any"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
                placeholder="0.0"
                className="flex-1 min-w-0 h-12 bg-black border-2 border-[#262626] rounded-none px-3 text-white outline-none focus:border-[#fcee0a]"
              />
              <button
                type="button"
                className="cp-btn cp-btn-outline !px-4"
                onClick={() => setAmount(limit > 0 ? String(limit) : '')}
              >
                Max
              </button>
            </div>

            {mode === 'unstake' && (
              <div className="grid sm:grid-cols-3 gap-2 mb-4" role="radiogroup" aria-label="Unstake speed">
                {[
                  { id: 'standard', t: 'Standard', s: 'Paid after the next round' },
                  { id: 'instant', t: 'Instant', s: 'Needs pool liquidity' },
                  { id: 'best', t: 'Best rate', s: 'Waits for round end' },
                ].map((o) => (
                  <button
                    key={o.id}
                    type="button"
                    role="radio"
                    aria-checked={kind === o.id}
                    className={tile(kind === o.id)}
                    onClick={() => setKind(o.id)}
                  >
                    <div className="font-bold uppercase text-sm">{o.t}</div>
                    <div className="font-mono text-[11px] text-white/60">{o.s}</div>
                  </button>
                ))}
              </div>
            )}

            <button
              type="button"
              className="cp-btn w-full text-center !py-4 disabled:opacity-40 disabled:cursor-not-allowed disabled:hover:bg-[#fcee0a]"
              disabled={busy}
              onClick={submit}
            >
              {busy ? 'Waiting for wallet...' : mode === 'stake' ? 'Stake' : 'Unstake'}
            </button>

            <p className="mt-3 text-xs text-white/50">
              {mode === 'stake'
                ? 'Staking needs a little extra TON for network fees, so your wallet will ask for slightly more than the amount you enter.'
                : 'Unstaking also needs a little TON for network fees.'}
              {info.rate ? ` 1 tsTON is about ${Number(info.rate).toFixed(4)} TON right now.` : ''}
            </p>
          </div>
        )}

        {info.withdrawals.length > 0 && (
          <div className="mt-5 border-t border-[#262626] pt-4">
            <div className="text-sm uppercase tracking-wider text-white/70 mb-2">Pending withdrawals</div>
            {info.withdrawals.map((w, i) => (
              <div key={i} className="text-sm text-white/70 font-mono">
                Estimated payout: {new Date(w.estimatedPayoutDateTime * 1000).toLocaleString()}
              </div>
            ))}
          </div>
        )}

        {TONSTAKERS_PARTNER_CODE ? (
          <p className="mt-4 text-xs text-white/50">
            THRUSTER may receive a referral reward from Tonstakers for stakes made here.
          </p>
        ) : null}
      </div>

      <div className="cut bg-[#0d0d0d] border-l-[3px] border-[#ff003c] p-6">
        <h3 className="text-2xl mb-3 flex items-center gap-2">
          <AlertTriangle className="h-6 w-6 text-[#ff003c]" /> Risks to know
        </h3>
        <ul className="list-disc list-inside space-y-1 text-white/70 text-sm">
          <li>The rate shown is variable and is not a promise of future returns.</li>
          <li>Smart contracts can have bugs, and a validator that misbehaves can cause losses.</li>
          <li>Withdrawals can take time, and tsTON can trade below the value of the TON behind it.</li>
          <li>Staking is done by Tonstakers, not by THRUSTER. Read their terms before staking.</li>
        </ul>
      </div>
    </div>
  );
}

const Defi = () => {
  const [tab, setTab] = useState('swap');

  const tabCls = (on) =>
    `flex items-center gap-2 px-5 py-3 font-bold uppercase tracking-[0.14em] text-sm border-b-2 transition-colors ${
      on ? 'border-[#fcee0a] text-[#fcee0a]' : 'border-transparent text-white/60 hover:text-white'
    }`;

  return (
    <div className="min-h-screen pt-24 md:pt-32 pb-16 px-3" data-testid="defi-page">
      <style>{css}</style>

      <div className="max-w-3xl mx-auto">
        <p className="font-mono text-sm text-[#00f0ff] mb-2">On TON</p>
        <h1 className="text-5xl md:text-7xl font-bold uppercase mb-3">
          <span className="text-[#fcee0a]">De</span>Fi
        </h1>
        <p className="text-lg text-white/60 mb-6">Swap tokens and stake TON, straight from your own wallet.</p>

        <div className="border-l-2 border-[#fcee0a] bg-[#fcee0a]/5 p-3 text-sm text-white/70 mb-8">
          Crypto can lose value and you can lose money. Nothing here is financial advice. THRUSTER does not hold your
          funds and does not promise returns.
        </div>

        <div role="tablist" className="flex border-b border-[#262626] mb-8">
          <button type="button" role="tab" aria-selected={tab === 'swap'} className={tabCls(tab === 'swap')} onClick={() => setTab('swap')}>
            <ArrowLeftRight className="h-4 w-4" /> Swap
          </button>
          <button type="button" role="tab" aria-selected={tab === 'stake'} className={tabCls(tab === 'stake')} onClick={() => setTab('stake')}>
            <Landmark className="h-4 w-4" /> Stake
          </button>
        </div>

        {tab === 'swap' ? <SwapWidget /> : <StakePanel />}
      </div>
    </div>
  );
};

export default Defi;