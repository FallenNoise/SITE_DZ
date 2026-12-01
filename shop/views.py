from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.http import HttpResponse
from django.utils.html import format_html
from django.middleware.csrf import get_token
from django.views.generic import ListView, DetailView, CreateView, UpdateView, DeleteView
from django.views import View
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib import messages
from django.db.models import Q
from .models import Product, Tag, Comment, Cart, CartItem, Order, OrderItem


class ProductListView(ListView):
    model = Product
    template_name = 'shop/index.html'
    context_object_name = 'products'
    paginate_by = 6

    def get_queryset(self):
        queryset = Product.objects.filter(
            status='published').order_by('-created_at')

        search_query = self.request.GET.get('q')
        if search_query:
            queryset = queryset.filter(
                Q(name__icontains=search_query) |
                Q(description__icontains=search_query) |
                Q(category__name__icontains=search_query) |
                Q(manufacturer__name__icontains=search_query) |
                Q(tags__name__icontains=search_query)
            ).distinct()

        tag_slug = self.kwargs.get('tag_slug')
        if tag_slug:
            self.tag = get_object_or_404(Tag, slug=tag_slug)
            queryset = queryset.filter(tags=self.tag)
        else:
            self.tag = None

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['current_tag'] = self.tag
        context['all_tags'] = Tag.objects.all()
        context['search_query'] = self.request.GET.get('q', '')
        return context


class ProductDetailView(DetailView):
    model = Product
    template_name = 'shop/product_detail.html'
    context_object_name = 'product'

    def get(self, request, *args, **kwargs):
        response = super().get(request, *args, **kwargs)
        if request.user.is_authenticated:
            self.object.viewed_by_users.add(request.user)
        return response


class ProductCreateView(LoginRequiredMixin, UserPassesTestMixin, CreateView):
    model = Product
    fields = ['name', 'category', 'manufacturer',
              'tags', 'description', 'price', 'image']
    template_name = 'shop/add_product.html'

    def test_func(self):
        return self.request.user.is_staff

    def form_valid(self, form):
        form.instance.owner = self.request.user
        return super().form_valid(form)


class ProductUpdateView(LoginRequiredMixin, UserPassesTestMixin, UpdateView):
    model = Product
    fields = ['name', 'category', 'manufacturer',
              'tags', 'description', 'price', 'image']
    template_name = 'shop/edit_product.html'
    def test_func(self): return self.request.user == self.get_object().owner


class ProductDeleteView(LoginRequiredMixin, UserPassesTestMixin, DeleteView):
    model = Product
    template_name = 'shop/confirm_delete.html'
    success_url = reverse_lazy('index')
    def test_func(self): return self.request.user == self.get_object().owner


class ToggleFavoriteView(LoginRequiredMixin, View):
    def post(self, request, pk):
        product = get_object_or_404(Product, pk=pk)
        if request.user in product.favorited_by.all():
            product.favorited_by.remove(request.user)
            is_fav = False
            level = 'warning'
            msg = f'Товар "{product.name}" удален из избранного.'
        else:
            product.favorited_by.add(request.user)
            is_fav = True
            level = 'success'
            msg = f'Товар "{product.name}" добавлен в избранное!'

        # Точечный HTMX-ответ из каталога: без перезагрузки страницы и сброса скролла
        if request.POST.get('inline_action') == '1':
            icon_class = 'bi-heart-fill' if is_fav else 'bi-heart'
            title_text = 'Удалить из избранного' if is_fav else 'В избранное'
            action_url = reverse('toggle_favorite', args=[product.pk])
            csrf_token = get_token(request)

            html = format_html(
                '<form action="{0}" method="post" class="m-0 p-0" '
                'hx-boost="false" hx-post="{0}" hx-target="this" hx-swap="outerHTML" hx-select="unset">'
                '<input type="hidden" name="csrfmiddlewaretoken" value="{1}">'
                '<input type="hidden" name="inline_action" value="1">'
                '<button type="submit" class="btn btn-action-icon p-0 border-0 text-danger fs-5 bg-transparent" title="{2}">'
                '<i class="bi {3}"></i>'
                '</button>'
                '</form>'
                '<div hx-swap-oob="beforeend:#toast-inbox">'
                '<div class="js-toast-source" data-level="{4}" data-text="{5}"></div>'
                '</div>',
                action_url,
                csrf_token,
                title_text,
                icon_class,
                level,
                msg,
            )
            return HttpResponse(html)

        if is_fav:
            messages.success(request, msg)
        else:
            messages.warning(request, msg)
        return redirect(request.META.get('HTTP_REFERER', 'index'))


class AddCommentView(LoginRequiredMixin, View):
    def post(self, request, pk):
        product = get_object_or_404(Product, pk=pk)
        text = request.POST.get('text')
        if text:
            Comment.objects.create(
                product=product, author=request.user, text=text)
            messages.success(request, 'Ваш комментарий успешно опубликован!')
        return redirect(product.get_absolute_url())


class ProfileView(LoginRequiredMixin, View):
    def get(self, request):
        my_products = Product.objects.filter(
            owner=request.user).order_by('-created_at')
        favorites = request.user.favorite_products.all()
        history = request.user.viewed_products.all()
        orders = Order.objects.filter(
            user=request.user).order_by('-created_at')
        my_comments = Comment.objects.filter(
            author=request.user).select_related('product').order_by('-created_at')

        return render(request, 'shop/profile.html', {
            'my_products': my_products,
            'favorites': favorites,
            'history': history,
            'orders': orders,
            'my_comments': my_comments,
        })


class CartView(LoginRequiredMixin, View):
    def get(self, request):
        cart, created = Cart.objects.get_or_create(user=request.user)
        total = sum(item.get_cost() for item in cart.items.all())
        return render(request, 'shop/cart.html', {'cart': cart, 'total': total})


class AddToCartView(LoginRequiredMixin, View):
    def post(self, request, pk):
        product = get_object_or_404(Product, pk=pk)
        cart, created = Cart.objects.get_or_create(user=request.user)
        cart_item, item_created = CartItem.objects.get_or_create(
            cart=cart, product=product)

        if not item_created:
            cart_item.quantity += 1
            cart_item.save()

        msg = f'Товар "{product.name}" добавлен в корзину!'

        # Точечный HTMX-ответ из каталога: обновляет бейдж корзины и показывает тост без скролла
        if request.POST.get('inline_action') == '1':
            cart_count = cart.items.count()
            cart_url = reverse('cart')
            badge_html = format_html(
                '<span class="position-absolute top-0 start-100 translate-middle badge rounded-pill bg-danger" '
                'style="font-size: 0.65rem;">{}</span>',
                cart_count,
            ) if cart_count > 0 else ''

            html = format_html(
                '<div id="cart-badge-container" class="d-inline-block" hx-swap-oob="outerHTML">'
                '<a href="{0}" class="btn btn-light btn-sm me-2 fw-bold text-dark position-relative" '
                'hx-boost="true" hx-target="#htmx-content" hx-select="#htmx-content" hx-push-url="true">'
                '<i class="bi bi-cart3"></i> Корзина{1}'
                '</a>'
                '</div>'
                '<div hx-swap-oob="beforeend:#toast-inbox">'
                '<div class="js-toast-source" data-level="success" data-text="{2}"></div>'
                '</div>',
                cart_url,
                badge_html,
                msg,
            )
            return HttpResponse(html)

        messages.success(request, msg)
        return redirect(request.META.get('HTTP_REFERER', 'index'))


class UpdateCartQuantityView(LoginRequiredMixin, View):
    def post(self, request, pk, action):
        cart_item = get_object_or_404(CartItem, pk=pk, cart__user=request.user)

        if action == 'increase':
            cart_item.quantity += 1
            cart_item.save()
        elif action == 'decrease':
            if cart_item.quantity > 1:
                cart_item.quantity -= 1
                cart_item.save()
            else:
                cart_item.delete()

        return redirect('cart')


class RemoveFromCartView(LoginRequiredMixin, View):
    def post(self, request, pk):
        cart_item = get_object_or_404(CartItem, pk=pk, cart__user=request.user)
        cart_item.delete()
        messages.warning(request, 'Товар удален из корзины.')
        return redirect('cart')


class CheckoutView(LoginRequiredMixin, View):
    def get(self, request):
        cart = get_object_or_404(Cart, user=request.user)
        if not cart.items.exists():
            messages.warning(request, "Ваша корзина пуста.")
            return redirect('index')

        total = sum(item.get_cost() for item in cart.items.all())
        return render(request, 'shop/checkout.html', {'cart': cart, 'total': total})

    def post(self, request):
        cart = get_object_or_404(Cart, user=request.user)
        if not cart.items.exists():
            return redirect('index')

        full_name = request.POST.get('full_name')
        phone = request.POST.get('phone')
        address = request.POST.get('address')
        payment_method = request.POST.get(
            'payment_method', 'cash')
        total = sum(item.get_cost() for item in cart.items.all())

        # 1. Создаем заказ с учетом оплаты
        order = Order.objects.create(
            user=request.user,
            full_name=full_name,
            phone=phone,
            address=address,
            payment_method=payment_method,
            total_price=total
        )

        # 2. Переносим товары из корзины в детали заказа
        for item in cart.items.all():
            OrderItem.objects.create(
                order=order, product=item.product, price=item.product.price, quantity=item.quantity
            )

        # 3. Очищаем корзину
        cart.items.all().delete()

        messages.success(
            request, f'Заказ #{order.pk} успешно оформлен! Мы свяжемся с вами в ближайшее время.')
        return redirect('profile')
