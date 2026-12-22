import { writeFileSync } from "node:fs";

import { renderHeadersFile } from "../edge/src/headers.ts";

writeFileSync(new URL("../web/public/_headers", import.meta.url), renderHeadersFile());
