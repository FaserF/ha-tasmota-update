import { customElement, state } from "lit/decorators.js";
import repoMeta from "virtual:ha-repo-meta";
import { HaPanelBase, haStandardPanelStyles, type HaRepoMeta } from "@faserf/ha-ui";
import { renderCustomView, type StandardSection } from "./views/custom-view";

@customElement("tasmota-fwupdate-panel")
export class HaIntegrationPanel extends HaPanelBase {
  static styles = [...HaPanelBase.baseStyles, haStandardPanelStyles];

  @state() private _stdSection: StandardSection = "status";

  protected get repoMeta(): HaRepoMeta {
    return repoMeta;
  }

  protected renderCustomSection() {
    return renderCustomView(repoMeta, this.hass, this._overview, {
      activeSection: this._stdSection,
      onSectionChange: (section) => (this._stdSection = section),
      onRefresh: () => this.getOverviewCallbacks().onReload(),
    });
  }
}
