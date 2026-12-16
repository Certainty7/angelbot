import { Fragment, useId, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import type { Choice, DemoCopy, Reply, Scenario } from '../i18n/home';

/*
 * Live preview of a Discord channel. The server render shows the first scenario in full, so the
 * hero is complete before (or without) hydration; React only adds switching and the confirm step.
 * No inline style attributes anywhere: the CSP keeps style-src free of 'unsafe-inline'.
 */

type Props = { copy: DemoCopy; dir: 'ltr' | 'rtl' };
type Outcome = Choice | null;

/** `**bold**` is the only formatting the bot's replies use. */
function rich(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, index) =>
    part.startsWith('**') && part.endsWith('**') ? <strong key={index}>{part.slice(2, -2)}</strong> : <Fragment key={index}>{part}</Fragment>,
  );
}

function BotMark() {
  return (
    <svg viewBox="0 0 64 64" aria-hidden="true" focusable="false">
      <ellipse className="mark__halo" cx="32" cy="12.5" rx="14.5" ry="4.6" fill="none" stroke="#F4C463" strokeWidth="3.4" />
      <path d="M14.5 54 32 23.5 49.5 54" fill="none" stroke="#EEF0F6" strokeWidth="6.2" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M23.4 43.2h17.2" fill="none" stroke="#EEF0F6" strokeWidth="5" strokeLinecap="round" />
    </svg>
  );
}

function MemberLine({ copy, children, fresh }: { copy: DemoCopy; children: ReactNode; fresh?: boolean }) {
  return (
    <div className="msg" data-new={fresh ? '' : undefined}>
      <span className="msg__avatar" aria-hidden="true">{copy.member.slice(0, 1)}</span>
      <div>
        <p className="msg__head">
          <span className="msg__name">{copy.member}</span>
          <span className="msg__meta">{copy.today}</span>
        </p>
        {children}
      </div>
    </div>
  );
}

function BotLine({ copy, reply, fresh }: { copy: DemoCopy; reply: Reply; fresh?: boolean }) {
  return (
    <div className="msg" data-new={fresh ? '' : undefined}>
      <span className="msg__avatar msg__avatar--bot" aria-hidden="true">
        <BotMark />
      </span>
      <div>
        <p className="msg__head">
          <span className="msg__name">{copy.bot}</span>
          <span className="msg__app">{copy.app}</span>
          <span className="msg__meta">{copy.today}</span>
        </p>
        {reply.kind === 'embed' ? (
          <div className="embed">
            <p className="embed__title">{reply.title}</p>
            <dl className="embed__fields">
              {reply.fields.map((field) => (
                <div key={field.name}>
                  <dt>{field.name}</dt>
                  <dd>
                    <code dir="ltr">{field.value}</code>
                  </dd>
                </div>
              ))}
            </dl>
          </div>
        ) : (
          <>
            <p className="msg__text">{rich(reply.text)}</p>
            {reply.ephemeral && (
              <p className="msg__ephemeral">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <path d="M2.06 12.35a1 1 0 0 1 0-.7 10.75 10.75 0 0 1 19.88 0 1 1 0 0 1 0 .7 10.75 10.75 0 0 1-19.88 0" />
                  <circle cx="12" cy="12" r="3" />
                </svg>
                {copy.onlyYou}
              </p>
            )}
          </>
        )}
      </div>
    </div>
  );
}

function Conversation({ copy, scenario, outcome, onChoose, fresh }: {
  copy: DemoCopy;
  scenario: Scenario;
  outcome: Outcome;
  onChoose: (choice: Outcome) => void;
  fresh: boolean;
}) {
  return (
    <>
      <MemberLine copy={copy} fresh={fresh}>
        {scenario.slash ? (
          <p className="msg__slash">
            {copy.used}
            <code dir="ltr">
              /{scenario.slash.name}
              {scenario.slash.args ? `  ${scenario.slash.args}` : ''}
            </code>
          </p>
        ) : (
          <p className="msg__text">{scenario.said}</p>
        )}
      </MemberLine>
      <BotLine copy={copy} reply={scenario.reply} fresh={fresh} />
      {scenario.choices && !outcome && (
        <div className="demo__choices" role="group" aria-label={copy.answer}>
          {scenario.choices.map((choice) => (
            <button key={choice.said} type="button" className="demo__choice" data-tone={choice.tone} onClick={() => onChoose(choice)}>
              {choice.said}
            </button>
          ))}
        </div>
      )}
      {outcome && (
        <>
          <MemberLine copy={copy} fresh>
            <p className="msg__text">{outcome.said}</p>
          </MemberLine>
          <BotLine copy={copy} reply={{ kind: 'text', text: outcome.reply }} fresh />
          <div className="demo__choices">
            <button type="button" className="demo__choice" onClick={() => onChoose(null)}>
              {copy.replay}
            </button>
          </div>
        </>
      )}
    </>
  );
}

export default function HeroDemo({ copy, dir }: Props) {
  const [active, setActive] = useState(0);
  const [outcome, setOutcome] = useState<Outcome>(null);
  const [touched, setTouched] = useState(false);
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);
  const base = useId();
  const scenario = copy.scenarios[active];

  const select = (index: number, focus = false) => {
    const count = copy.scenarios.length;
    const next = (index + count) % count;
    setActive(next);
    setOutcome(null);
    setTouched(true);
    if (focus) tabs.current[next]?.focus();
  };

  const onKey = (event: KeyboardEvent<HTMLButtonElement>) => {
    const forward = dir === 'rtl' ? 'ArrowLeft' : 'ArrowRight';
    const back = dir === 'rtl' ? 'ArrowRight' : 'ArrowLeft';
    if (event.key === forward) select(active + 1, true);
    else if (event.key === back) select(active - 1, true);
    else if (event.key === 'Home') select(0, true);
    else if (event.key === 'End') select(copy.scenarios.length - 1, true);
    else return;
    event.preventDefault();
  };

  return (
    <div className="demo">
      <span className="shine-border" aria-hidden="true" />
      <div className="demo__bar">
        <span className="demo__dots" aria-hidden="true">
          <i />
          <i />
          <i />
        </span>
        <span className="demo__channel">
          <span aria-hidden="true">#</span>
          {copy.channel}
        </span>
      </div>
      <div className="demo__tabs" role="tablist" aria-label={copy.tablist}>
        {copy.scenarios.map((item, index) => (
          <button
            key={item.id}
            ref={(node) => {
              tabs.current[index] = node;
            }}
            type="button"
            role="tab"
            id={`${base}-tab-${item.id}`}
            aria-selected={index === active}
            aria-controls={`${base}-panel`}
            tabIndex={index === active ? 0 : -1}
            className="demo__tab"
            data-mono={item.mono ? '' : undefined}
            dir={item.mono ? 'ltr' : undefined}
            onClick={() => select(index)}
            onKeyDown={onKey}
          >
            {item.tab}
          </button>
        ))}
      </div>
      <div className="demo__body" role="tabpanel" id={`${base}-panel`} aria-labelledby={`${base}-tab-${scenario.id}`} aria-live="polite">
        <Conversation
          key={`${scenario.id}-${outcome ? 'done' : 'open'}`}
          copy={copy}
          scenario={scenario}
          outcome={outcome}
          fresh={touched}
          onChoose={(choice) => {
            setTouched(true);
            setOutcome(choice);
          }}
        />
      </div>
      <p className="demo__foot">{copy.foot}</p>
    </div>
  );
}
