from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    number_of_areas = fields.Integer(
        string='Number of Areas',
        default=0,
    )
    area_ids = fields.One2many(
        'sale.order.area',
        'order_id',
        string='Areas',
    )
    area_allocation_ids = fields.One2many(
        'sale.order.area.allocation',
        'order_id',
        string='Area Allocations',
    )

    def write(self, vals):
        res = super().write(vals)
        if 'number_of_areas' in vals:
            self._sync_areas()
        return res

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        for order in orders:
            if order.number_of_areas > 0:
                order._sync_areas()
        return orders

    def _sync_areas(self):
        """Synchronize area records based on number_of_areas."""
        for order in self:
            current_areas = order.area_ids.sorted('sequence')
            current_count = len(current_areas)
            target_count = max(order.number_of_areas, 0)

            if current_count < target_count:
                # Add missing areas
                for i in range(current_count, target_count):
                    self.env['sale.order.area'].create({
                        'order_id': order.id,
                        'name': 'Level %02d' % (i + 1),
                        'sequence': (i + 1) * 10,
                    })
            elif current_count > target_count:
                # Remove excess areas (from the end)
                areas_to_remove = current_areas[target_count:]
                areas_to_remove.unlink()

    def get_area_matrix_data(self):
        """Return matrix data for the area allocation widget."""
        self.ensure_one()
        # Aggregate order line quantities by product template
        products = {}
        for line in self.order_line:
            tmpl = line.product_template_id
            if not tmpl:
                continue
            if tmpl.id not in products:
                products[tmpl.id] = {
                    'template_id': tmpl.id,
                    'display_name': tmpl.display_name,
                    'total_qty': 0.0,
                }
            products[tmpl.id]['total_qty'] += line.product_uom_qty

        # Get areas sorted by sequence
        areas = [{
            'id': area.id,
            'name': area.name,
            'sequence': area.sequence,
        } for area in self.area_ids.sorted('sequence')]

        # Get allocations as {template_id}_{area_id} -> qty
        allocations = {}
        for alloc in self.area_allocation_ids:
            key = '%s_%s' % (alloc.product_template_id.id, alloc.area_id.id)
            allocations[key] = alloc.allocated_qty

        # Compute available qty per product template
        product_list = []
        for pid, pdata in products.items():
            allocated_total = sum(
                allocations.get('%s_%s' % (pid, a['id']), 0.0)
                for a in areas
            )
            pdata['available_qty'] = pdata['total_qty'] - allocated_total
            product_list.append(pdata)

        return {
            'areas': areas,
            'products': product_list,
            'allocations': allocations,
        }

    def save_area_allocation(self, product_template_id, area_id, qty):
        """Save or update an area allocation for a product template."""
        self.ensure_one()
        qty = max(float(qty), 0.0)

        alloc = self.area_allocation_ids.filtered(
            lambda a: a.product_template_id.id == product_template_id
            and a.area_id.id == area_id
        )
        if alloc:
            if qty == 0:
                alloc.unlink()
            else:
                alloc.allocated_qty = qty
        elif qty > 0:
            self.env['sale.order.area.allocation'].create({
                'order_id': self.id,
                'product_template_id': product_template_id,
                'area_id': area_id,
                'allocated_qty': qty,
            })

        # Validate total allocation does not exceed order line qty
        self._validate_area_allocations()
        return self.get_area_matrix_data()

    def save_area_name(self, area_id, name):
        """Update an area's name."""
        self.ensure_one()
        area = self.area_ids.filtered(lambda a: a.id == area_id)
        if area:
            area.name = name
        return True

    def _validate_area_allocations(self):
        """Validate that allocations don't exceed total quantities."""
        for order in self:
            products = {}
            for line in order.order_line:
                tmpl_id = line.product_template_id.id
                if tmpl_id not in products:
                    products[tmpl_id] = {
                        'name': line.product_template_id.display_name,
                        'total_qty': 0.0,
                    }
                products[tmpl_id]['total_qty'] += line.product_uom_qty

            for alloc in order.area_allocation_ids:
                tmpl_id = alloc.product_template_id.id
                if tmpl_id in products:
                    products[tmpl_id].setdefault('allocated', 0.0)
                    products[tmpl_id]['allocated'] += alloc.allocated_qty

            for tmpl_id, data in products.items():
                allocated = data.get('allocated', 0.0)
                if allocated > data['total_qty']:
                    raise ValidationError(
                        _('Total allocated quantity (%(allocated)s) for "%(product)s" '
                          'exceeds the order quantity (%(total)s).',
                          allocated=allocated,
                          product=data['name'],
                          total=data['total_qty'],
                        )
                    )
