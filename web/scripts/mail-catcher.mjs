// A local e-mail server for testing: it receives the messages of the application and prints them,
// with their links, instead of sending them anywhere. Listens on this computer only.
//
//   node scripts/mail-catcher.mjs          (port 1025)
//   then in web/.env.local: SMTP_URL=smtp://127.0.0.1:1025  and  MAIL_FROM=GetHired <test@localhost>
import { simpleParser } from "mailparser";
import { SMTPServer } from "smtp-server";

const port = Number(process.argv[2] ?? 1025);

const server = new SMTPServer({
  authOptional: true,
  disabledCommands: ["STARTTLS", "AUTH"], // on this computer only: nothing to protect, nothing to leak
  onData(stream, _session, done) {
    simpleParser(stream).then((mail) => {
      console.log("\n----- message received -----");
      console.log(`To:      ${mail.to?.text ?? ""}`);
      console.log(`Subject: ${mail.subject ?? ""}`);
      console.log(mail.text ?? "");
      done();
    }, done);
  },
});

server.listen(port, "127.0.0.1", () => console.log(`Local mail catcher on 127.0.0.1:${port} (Ctrl+C to stop).`));
