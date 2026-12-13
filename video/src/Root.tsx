import { Composition } from "remotion";
import { CursorCastEnsemble, CURSOR_CAST_ENSEMBLE_DURATION } from "./interaction/collab-cursor-moves/CursorCastEnsemble";
import { CasemoorExplain, CASEMOOR_EXPLAIN_DURATION } from "./CasemoorExplain";

export const RemotionRoot = () => {
  return (
    <>
      <Composition
        id="CasemoorExplain"
        component={CasemoorExplain}
        durationInFrames={CASEMOOR_EXPLAIN_DURATION}
        fps={30}
        width={1920}
        height={1080}
      />
      <Composition
        id="CasemoorPromo"
        component={CursorCastEnsemble}
        durationInFrames={CURSOR_CAST_ENSEMBLE_DURATION}
        fps={30}
        width={1920}
        height={1080}
      />
    </>
  );
};
