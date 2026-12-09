namespace UnityEngine.Rendering.Universal
{
    public class UniversalRenderPipelineAsset : UnityEngine.Rendering.RenderPipelineAsset
    {
        public float renderScale { get; set; }
        public float shadowDistance { get; set; }
        protected override UnityEngine.Rendering.RenderPipeline CreatePipeline() => null;
    }
}
