import { Fragment, useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import type { Choice, DemoCopy, Reply, Scenario } from '../i18n/home';
import { MARK } from '../lib/mark';

/*
 * Live preview of a Discord channel. The server render shows the first scenario in full, so the
 * hero is complete before (or without) hydration; React only adds switching and the confirm step.
 * No inline style attributes anywhere: the CSP keeps style-src free of 'unsafe-inline'.
 */

type Props = { copy: DemoCopy; dir: 'ltr' | 'rtl' };
type Outcome = Choice | null;

const BIDI_SPLIT = /(@[A-Za-z0-9_][A-Za-z0-9_.-]*|\/[A-Za-z][A-Za-z0-9_-]*)/g;
const BIDI_TOKEN = /^(@[A-Za-z0-9_][A-Za-z0-9_.-]*|\/[A-Za-z][A-Za-z0-9_-]*)$/;

/** Latin handles and slash commands stay LTR inside RTL Arabic sentences. */
function bidi(text: string): ReactNode[] {
  return text.split(BIDI_SPLIT).map((part, index) =>
    BIDI_TOKEN.test(part) ? <bdi key={index} dir="ltr">{part}</bdi> : <Fragment key={index}>{part}</Fragment>,
  );
}

/** `**bold**` is the only formatting the bot's replies use. */
function rich(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, index) =>
    part.startsWith('**') && part.endsWith('**') ? (
      <strong key={index}>{bidi(part.slice(2, -2))}</strong>
    ) : (
      <Fragment key={index}>{bidi(part)}</Fragment>
    ),
  );
}

// The avatar sits on the dark tile of a Discord message in both themes, so the mark stays light.
function BotMark() {
  return (
    <svg className="mark" viewBox={MARK.viewBox} width={24} height={24} aria-hidden="true" focusable="false">
      <path d={MARK.leftLeg} fill="currentColor" />
      <path d={MARK.rightLeg} fill="currentColor" />
      <circle className="mark__dot" cx={MARK.dot.cx} cy={MARK.dot.cy} r={MARK.dot.r} />
    </svg>
  );
}

function MemberLine({ copy, children, fresh }: { copy: DemoCopy; children: ReactNode; fresh?: boolean }) {
  return (
    <div className="msg" data-new={fresh ? 'member' : undefined}>
      <span className="msg__avatar" aria-hidden="true" dir="ltr">{copy.member.slice(0, 1)}</span>
      <div>
        <p className="msg__head">
          <span className="msg__name" dir="ltr">{copy.member}</span>
          <span className="msg__meta">{copy.today}</span>
        </p>
        {children}
      </div>
    </div>
  );
}

function BotLine({ copy, reply, fresh }: { copy: DemoCopy; reply: Reply; fresh?: boolean }) {
  return (
    <div className="msg" data-new={fresh ? 'bot' : undefined}>
      <span className="msg__avatar msg__avatar--bot" aria-hidden="true">
        <BotMark />
      </span>
      <div>
        <p className="msg__head">
          <span className="msg__name" dir="ltr">{copy.bot}</span>
          <span className="msg__app" dir="ltr">{copy.app}</span>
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
            <code>
              <bdi dir="ltr">
                /{scenario.slash.name}
                {scenario.slash.args ? `  ${scenario.slash.args}` : ''}
              </bdi>
            </code>
          </p>
        ) : (
          <p className="msg__text">{rich(scenario.said ?? '')}</p>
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
            <p className="msg__text">{rich(outcome.said)}</p>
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
  const panel = useRef<HTMLDivElement>(null);
  // A choice or Replay remounts the conversation (its key changes), which removes the focused
  // button. After either, focus moves to the first button of the new state: Replay after a choice,
  // the first choice after Replay.
  const refocus = useRef(false);
  const base = useId();
  const scenario = copy.scenarios[active];

  useEffect(() => {
    if (!refocus.current) return;
    refocus.current = false;
    panel.current?.querySelector<HTMLButtonElement>('.demo__choice')?.focus();
  }, [outcome]);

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
      <div className="demo__bar">
        <span className="demo__tag" aria-hidden="true">{copy.liveTag}</span>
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
            {item.mono ? <bdi dir="ltr">{item.tab}</bdi> : item.tab}
          </button>
        ))}
      </div>
      <div ref={panel} className="demo__body" role="tabpanel" id={`${base}-panel`} aria-labelledby={`${base}-tab-${scenario.id}`}>
        <Conversation
          key={`${scenario.id}-${outcome ? 'done' : 'open'}`}
          copy={copy}
          scenario={scenario}
          outcome={outcome}
          fresh={touched}
          onChoose={(choice) => {
            refocus.current = true;
            setTouched(true);
            setOutcome(choice);
          }}
        />
      </div>
      {/* Only the bot's answer to a choice is announced; switching tabs is announced by the tabs. */}
      <p className="visually-hidden" aria-live="polite">
        {outcome ? outcome.reply.replace(/\*\*/g, '') : ''}
      </p>
      <p className="demo__foot">{copy.foot}</p>
    </div>
  );
}
