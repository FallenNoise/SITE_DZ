import re
from django import forms
from django.contrib.auth import authenticate, get_user_model, password_validation
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

User = get_user_model()
USERNAME_REGEX = re.compile(r'^[\w.@+-]+$')


class BootstrapValidationMixin:
    """Автоматически добавляет класс is-invalid к полям, не прошедшим проверку."""

    def full_clean(self):
        super().full_clean()
        for field_name in self.errors:
            if field_name in self.fields:
                css = self.fields[field_name].widget.attrs.get('class', '')
                if 'is-invalid' not in css:
                    self.fields[field_name].widget.attrs['class'] = f'{css} is-invalid'.strip(
                    )


class CustomAuthenticationForm(BootstrapValidationMixin, AuthenticationForm):
    username = forms.CharField(
        label='Имя пользователя',
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Введите имя пользователя',
            'autocomplete': 'username',
            'autofocus': True,
        }),
        error_messages={
            'required': 'Введите имя пользователя.',
        },
    )
    password = forms.CharField(
        label='Пароль',
        strip=False,
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Введите пароль',
            'autocomplete': 'current-password',
        }),
        error_messages={
            'required': 'Введите пароль.',
        },
    )

    def clean(self):
        username = self.cleaned_data.get('username')
        password = self.cleaned_data.get('password')

        if username and password:
            user_obj = User.objects.filter(username=username).first()

            if user_obj is None:
                self.add_error(
                    'username',
                    f'Пользователь с логином «{username}» не существует. Проверьте правильность написания или зарегистрируйтесь.',
                )
                return self.cleaned_data

            if not user_obj.is_active:
                self.add_error(
                    'username',
                    'Этот аккаунт отключён. Обратитесь к администратору.',
                )
                return self.cleaned_data

            self.user_cache = authenticate(
                self.request,
                username=username,
                password=password,
            )
            if self.user_cache is None:
                self.add_error(
                    'password',
                    'Неверный пароль для указанного пользователя. Проверьте раскладку клавиатуры и Caps Lock.',
                )
                return self.cleaned_data

        return self.cleaned_data


class CustomUserCreationForm(BootstrapValidationMixin, UserCreationForm):
    error_messages = {
        'password_mismatch': 'Введённые пароли не совпадают. Пожалуйста, повторите пароль точно так же.',
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields['username'].label = 'Имя пользователя'
        self.fields['username'].widget.attrs.update({
            'class': 'form-control',
            'placeholder': 'Например: orange_fan',
            'autocomplete': 'username',
        })
        self.fields['username'].error_messages.update({
            'required': 'Укажите имя пользователя.',
            'unique': 'Пользователь с таким именем уже зарегистрирован. Придумайте другой логин.',
            'invalid': 'Недопустимые символы в имени пользователя. Разрешены только буквы, цифры и знаки @ . + - _ (без пробелов).',
            'max_length': 'Имя пользователя не может быть длиннее 150 символов.',
        })

        self.fields['password1'].label = 'Пароль'
        self.fields['password1'].widget.attrs.update({
            'class': 'form-control',
            'placeholder': 'Минимум 8 символов',
            'autocomplete': 'new-password',
        })
        self.fields['password1'].error_messages.update({
            'required': 'Придумайте и введите пароль.',
        })

        self.fields['password2'].label = 'Подтверждение пароля'
        self.fields['password2'].widget.attrs.update({
            'class': 'form-control',
            'placeholder': 'Повторите пароль ещё раз',
            'autocomplete': 'new-password',
        })
        self.fields['password2'].error_messages.update({
            'required': 'Повторите пароль для подтверждения.',
        })

    def clean_username(self):
        username = self.cleaned_data.get('username', '')
        if len(username) > 150:
            raise forms.ValidationError(
                'Имя пользователя не должно превышать 150 символов.')
        if not USERNAME_REGEX.match(username):
            raise forms.ValidationError(
                'Имя пользователя может содержать только буквы, цифры и символы @ . + - _ (без пробелов и спецзнаков).'
            )
        if User.objects.filter(username=username).exists():
            raise forms.ValidationError(
                f'Логин «{username}» уже занят. Выберите другое имя пользователя.'
            )
        return username

    def _post_clean(self):
        # Вызываем валидацию ModelForm, но проверяем требования сложности сразу на поле password1
        forms.ModelForm._post_clean(self)
        password = self.cleaned_data.get('password1')
        if password:
            try:
                password_validation.validate_password(password, self.instance)
            except forms.ValidationError as error:
                self.add_error('password1', error)
