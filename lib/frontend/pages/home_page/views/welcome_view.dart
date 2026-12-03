import 'package:material_ui/material_ui.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:smooth_page_indicator/smooth_page_indicator.dart';
import 'package:watmap/frontend/blocs/settings_bloc/settings_bloc.dart';
import 'package:watmap/frontend/theme/app_theme.dart';

class WelcomeView extends StatefulWidget {
  const WelcomeView({super.key});

  @override
  State<WelcomeView> createState() => _WelcomeViewState();
}

class _WelcomeViewState extends State<WelcomeView> {
  final PageController _pageController = PageController();
  int _currentPage = 0;

  static const _pages = [
    (
      icon: Icons.map_rounded,
      title: 'Welcome to WatMap',
      description:
          'Discover a smarter way to navigate and explore the University of Waterloo campus.',
    ),
    (
      icon: Icons.explore_rounded,
      title: 'Explore with Confidence',
      description:
          'Find the best indoor corridors, bridges, and underground tunnels effortlessly.',
    ),
    (
      icon: Icons.add_location_alt_rounded,
      title: 'Community Powered',
      description:
          'Report newly discovered routes or suggest improvements directly on GitHub.',
    ),
    (
      icon: Icons.celebration_rounded,
      title: 'Ready to Go',
      description:
          'Tap any two buildings on the map to get step-by-step campus directions.',
    ),
  ];

  @override
  void dispose() {
    _pageController.dispose();
    super.dispose();
  }

  void _completeOnboarding() {
    context.read<SettingsBloc>().add(NotNewUsr());
  }

  void _goToPage(int index) {
    _pageController.animateToPage(
      index,
      duration: AppMotion.enterDuration,
      curve: AppMotion.emphasizedDecelerate,
    );
  }

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    final textTheme = Theme.of(context).textTheme;
    final isLastPage = _currentPage == _pages.length - 1;

    return Scaffold(
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 480),
            child: Padding(
              padding: const EdgeInsets.all(AppSpacing.lg),
              child: Column(
                children: [
                  Align(
                    alignment: Alignment.centerRight,
                    child:
                        isLastPage
                            ? const SizedBox(height: 48)
                            : TextButton(
                              onPressed: _completeOnboarding,
                              child: const Text('Skip'),
                            ),
                  ),
                  Expanded(
                    child: PageView.builder(
                      controller: _pageController,
                      itemCount: _pages.length,
                      onPageChanged: (index) {
                        setState(() => _currentPage = index);
                      },
                      itemBuilder: (context, index) {
                        final page = _pages[index];
                        return Column(
                          mainAxisAlignment: MainAxisAlignment.center,
                          children: [
                            Container(
                              width: 96,
                              height: 96,
                              decoration: BoxDecoration(
                                color: colorScheme.primaryContainer,
                                borderRadius: BorderRadius.circular(
                                  AppRadii.extraLarge,
                                ),
                              ),
                              child: Icon(
                                page.icon,
                                size: 48,
                                color: colorScheme.onPrimaryContainer,
                              ),
                            ),
                            const SizedBox(height: AppSpacing.xl),
                            Text(
                              page.title,
                              style: textTheme.headlineMedium?.copyWith(
                                color: colorScheme.onSurface,
                                fontWeight: FontWeight.w600,
                              ),
                              textAlign: TextAlign.center,
                            ),
                            const SizedBox(height: AppSpacing.sm),
                            Text(
                              page.description,
                              style: textTheme.bodyLarge?.copyWith(
                                color: colorScheme.onSurfaceVariant,
                              ),
                              textAlign: TextAlign.center,
                            ),
                          ],
                        );
                      },
                    ),
                  ),
                  SmoothPageIndicator(
                    controller: _pageController,
                    count: _pages.length,
                    onDotClicked: _goToPage,
                    effect: ExpandingDotsEffect(
                      dotHeight: 8,
                      dotWidth: 8,
                      activeDotColor: colorScheme.primary,
                      dotColor: colorScheme.outlineVariant,
                    ),
                  ),
                  const SizedBox(height: AppSpacing.lg),
                  Row(
                    children: [
                      if (_currentPage > 0)
                        TextButton(
                          onPressed: () => _goToPage(_currentPage - 1),
                          child: const Text('Back'),
                        )
                      else
                        const Spacer(),
                      if (_currentPage > 0) const Spacer(),
                      FilledButton(
                        onPressed:
                            isLastPage
                                ? _completeOnboarding
                                : () => _goToPage(_currentPage + 1),
                        child: Text(isLastPage ? 'Get started' : 'Next'),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
