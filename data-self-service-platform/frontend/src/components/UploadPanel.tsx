import { useState } from "react";

interface Props {
  onUpload: (name: string, csvText: string) => Promise<void>;
}

const SAMPLE = `cust_id,full_name,email_address,zip,plan,premium
C001,Ada Lovelace,ada@example.com,14201,GOLD,120.50
C002,Grace Hopper,grace@example.com,75201,SILVER,95.00
C003,Alan Turing,bad-email,ABC,BRONZE,80.00`;

export default function UploadPanel({ onUpload }: Props) {
  const [name, setName] = useState("client_onboarding.csv");
  const [text, setText] = useState(SAMPLE);

  return (
    <section>
      <h2>1. Upload a client file</h2>
      <p>CSV is parsed in the browser preview and staged by the FastAPI backend.</p>
      <label>
        File name
        <input value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <label>
        CSV text
        <textarea rows={8} cols={72} value={text} onChange={(e) => setText(e.target.value)} />
      </label>
      <button type="button" onClick={() => void onUpload(name, text)}>
        Upload and stage
      </button>
    </section>
  );
}
