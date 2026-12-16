/** Every test renders with the explanations as the server serves them for software (``scripts/ai_roi_fixtures.py``
 *  writes them), as the module provides them in the app. */
import type { AiRoiDefinitionsV2 } from "../api";
import { setDefinitions } from "../lib/aiRoiTerms";
import definitions from "./fixtures/aiRoi/software.definitions.json";

setDefinitions(definitions as AiRoiDefinitionsV2);
