/** @odoo-module */

import { Component, useState, onWillStart, onWillUpdateProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";

export class AreaAllocationMatrix extends Component {
    static template = "sale_area_allocation.AreaAllocationMatrix";
    static props = {
        record: { type: Object, optional: true },
        "*": true,
    };

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.state = useState({
            areas: [],
            products: [],
            allocations: {},
            isLoading: true,
            isSaving: false,
        });

        onWillStart(async () => {
            await this._loadData();
        });

        onWillUpdateProps(async (nextProps) => {
            await this._loadData(nextProps);
        });
    }

    get recordId() {
        return this.props.record && this.props.record.data.id;
    }

    get numberOfAreas() {
        return this.props.record && this.props.record.data.number_of_areas || 0;
    }

    async _loadData(props) {
        const record = (props && props.record) || this.props.record;
        const recordId = record && record.data.id;
        if (!recordId) {
            this.state.isLoading = false;
            return;
        }
        try {
            const data = await this.orm.call(
                "sale.order",
                "get_area_matrix_data",
                [recordId]
            );
            this.state.areas = data.areas || [];
            this.state.products = data.products || [];
            this.state.allocations = data.allocations || {};
            this.state.isLoading = false;
        } catch (error) {
            this.state.isLoading = false;
            console.error("Error loading area matrix data:", error);
        }
    }

    getAllocation(templateId, areaId) {
        const key = `${templateId}_${areaId}`;
        return this.state.allocations[key] || 0;
    }

    getAvailableQty(product) {
        let allocated = 0;
        for (const area of this.state.areas) {
            allocated += this.getAllocation(product.template_id, area.id);
        }
        return product.total_qty - allocated;
    }

    async onAllocationChange(templateId, areaId, ev) {
        const qty = parseFloat(ev.target.value) || 0;
        if (qty < 0) {
            ev.target.value = 0;
            return;
        }

        // Client-side check: total allocation must not exceed total qty
        const product = this.state.products.find(
            (p) => p.template_id === templateId
        );
        if (product) {
            let totalAllocated = 0;
            for (const area of this.state.areas) {
                if (area.id === areaId) {
                    totalAllocated += qty;
                } else {
                    totalAllocated += this.getAllocation(templateId, area.id);
                }
            }
            if (totalAllocated > product.total_qty) {
                this.notification.add(
                    _t(
                        "Total allocated quantity (%(allocated)s) exceeds the order quantity (%(total)s) for \"%(product)s\".",
                        {
                            allocated: totalAllocated,
                            total: product.total_qty,
                            product: product.display_name,
                        }
                    ),
                    { type: "danger" }
                );
                ev.target.value = this.getAllocation(templateId, areaId);
                return;
            }
        }

        this.state.isSaving = true;
        try {
            const data = await this.orm.call(
                "sale.order",
                "save_area_allocation",
                [this.recordId, templateId, areaId, qty]
            );
            this.state.areas = data.areas || [];
            this.state.products = data.products || [];
            this.state.allocations = data.allocations || {};
        } catch (error) {
            this.notification.add(
                error.message || _t("Failed to save allocation."),
                { type: "danger" }
            );
            // Reload to get correct state
            await this._loadData();
        }
        this.state.isSaving = false;
    }

    async onAreaNameChange(areaId, ev) {
        const name = ev.target.value.trim();
        if (!name) {
            const area = this.state.areas.find((a) => a.id === areaId);
            ev.target.value = area ? area.name : "";
            return;
        }

        try {
            await this.orm.call(
                "sale.order",
                "save_area_name",
                [this.recordId, areaId, name]
            );
            // Update local state
            const area = this.state.areas.find((a) => a.id === areaId);
            if (area) {
                area.name = name;
            }
        } catch (error) {
            this.notification.add(
                _t("Failed to update area name."),
                { type: "danger" }
            );
        }
    }

    formatQty(value) {
        return parseFloat(value) || 0;
    }
}

export const areaAllocationMatrix = {
    component: AreaAllocationMatrix,
};
registry
    .category("view_widgets")
    .add("area_allocation_matrix", areaAllocationMatrix);
