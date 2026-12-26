import { Composition } from "remotion";
import { Presenter, TOTAL_FRAMES } from "./Presenter";

export const RemotionRoot: React.FC = () => (
  <Composition id="Presenter" component={Presenter} durationInFrames={TOTAL_FRAMES} fps={30} width={1080} height={1920} />
);
