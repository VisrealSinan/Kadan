import { CHAT_STARTERS, sayHello } from "./chatActions";

/** A new chat's greeting: who to talk to, an optional hint, and starters that fill the message box. */
export default function ChatWelcome({ name, hint, onPick }: {
  name: string;
  hint?: string;
  /** Leave out to hide the starters, for example while chat isn't ready. */
  onPick?: (text: string) => void;
}) {
  return (
    <div className="chat-welcome">
      <h2>{sayHello(name)}</h2>
      {hint && <p className="chat-welcome-hint">{hint}</p>}
      {onPick && (
        <ul className="chat-starters" aria-label="Ideas to start with">
          {CHAT_STARTERS.map(text => (
            <li key={text}><button type="button" onClick={() => onPick(text)}>{text}</button></li>
          ))}
        </ul>
      )}
    </div>
  );
}
