// The videos this project can render: two films, each in two shapes. Scenes read the size and lay themselves out.
import { Composition } from "remotion";
import { ARCADE_FRAMES, ArcadeVideo } from "./arcade/Arcade";
import { PROMO_FRAMES, PromoVideo } from "./promo/Promo";
import { FPS } from "./lib";

export function Root() {
  return (
    <>
      {/* 76 s retro arcade feature tour: one load, five levels */}
      <Composition id="Arcade16x9" component={ArcadeVideo} durationInFrames={ARCADE_FRAMES} fps={FPS} width={1920} height={1080} />
      <Composition id="Arcade9x16" component={ArcadeVideo} durationInFrames={ARCADE_FRAMES} fps={FPS} width={1080} height={1920} />
      {/* 38 s promo in Continuity's own colours */}
      <Composition id="Promo16x9" component={PromoVideo} durationInFrames={PROMO_FRAMES} fps={FPS} width={1920} height={1080} />
      <Composition id="Promo9x16" component={PromoVideo} durationInFrames={PROMO_FRAMES} fps={FPS} width={1080} height={1920} />
    </>
  );
}
